"""Fixed-window experiment decisions and constrained budget scenarios."""
import json
import math
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from scipy.stats import binomtest, fisher_exact

EXPERIMENT_SQL = Path(__file__).with_name("sql") / "experiments.sql"
VARIANTS = ("Control", "Treatment")


def wilson(success, total):
    p = success / total
    z = 1.959963984540054
    scale = 1 + z * z / total
    center = (p + z * z / (2 * total)) / scale
    radius = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / scale
    return max(0, center - radius), min(1, center + radius)


def experiment_results(db, experiments):
    db.execute("CREATE TABLE assignments(experiment, variant, mature, purchased)")
    names, conflicts, rows = set(), {}, []
    for test in experiments:
        name = test["name"]
        start, end, cutoff = map(date.fromisoformat, (test["start"], test["end"], test["cutoff"]))
        window = timedelta(days=test["window_days"])
        if name in names or not start < end or window.days < 1 or not 0 < test["split"] < 1:
            raise ValueError("invalid experiment design")
        names.add(name)
        assigned = {}
        conflict_units = set()
        for row in test["assignments"]:
            day = date.fromisoformat(row["assigned"])
            if not start <= day < end or day > cutoff:
                continue
            variant = row["variant"]
            if variant not in VARIANTS:
                raise ValueError("unknown experiment variant")
            outcome = date.fromisoformat(row["purchased"]) if row.get("purchased") else None
            mature = day + window <= cutoff
            purchased = mature and outcome is not None and day <= outcome < day + window
            unit = row["unit"]
            if unit in assigned and assigned[unit][1] != variant:
                conflict_units.add(unit)
            if unit not in assigned or (day, variant) < assigned[unit][:2]:
                assigned[unit] = (day, variant, mature, purchased)
            elif (day, variant) == assigned[unit][:2] and purchased:
                assigned[unit] = (day, variant, mature, True)
        conflicts[name] = len(conflict_units)
        rows.extend((name, variant, mature, purchased) for _, variant, mature, purchased in assigned.values())
    db.executemany("INSERT INTO assignments VALUES(?,?,?,?)", rows)
    counts = {(row["experiment"], row["variant"]): dict(row)
              for row in db.execute(EXPERIMENT_SQL.read_text())}
    return [_evaluate(test, counts, conflicts[test["name"]]) for test in experiments]


def _evaluate(test, counts, conflicts):
    name = test["name"]
    arms = [counts.get((name, variant), dict(variant=variant, assigned=0, eligible=0, outcomes=0))
            for variant in VARIANTS]
    total = sum(arm["assigned"] for arm in arms)
    srm = binomtest(arms[1]["assigned"], total, test["split"]).pvalue if total else None
    for arm in arms:
        arm["rate"] = arm["outcomes"] / arm["eligible"] if arm["eligible"] else None
    lift = relative = interval = p = None
    control, treatment = arms
    if control["eligible"] and treatment["eligible"]:
        c, t = control["rate"], treatment["rate"]
        lift = t - c
        relative = lift / c if c else None
        cl, ch = wilson(control["outcomes"], control["eligible"])
        tl, th = wilson(treatment["outcomes"], treatment["eligible"])
        interval = (lift - math.hypot(t - tl, ch - c), lift + math.hypot(th - t, c - cl))
        table = [[arm["outcomes"], arm["eligible"] - arm["outcomes"]] for arm in arms]
        p = fisher_exact(table).pvalue

    status, reason = "Hold", "The confidence interval does not establish the minimum worthwhile lift."
    if conflicts or (srm is not None and srm < .01):
        status, reason = "Investigate", "Resolve assignment conflicts or sample-ratio mismatch."
    elif date.fromisoformat(test["end"]) - timedelta(days=1) + timedelta(days=test["window_days"]) > date.fromisoformat(test["cutoff"]):
        reason = "The fixed assignment and outcome windows are still open."
    elif any(arm["eligible"] < test["min_sample"] for arm in arms):
        reason = "At least one arm has fewer eligible units than the predefined minimum."
    elif p is not None and p < .05 and interval[0] >= test["minimum_lift"]:
        status, reason = "Ship", "The lower confidence bound exceeds the predefined worthwhile lift."
    return dict(name=name, campaign=test["campaign"], arms=arms, lift=lift, relative_lift=relative,
                interval=interval, p=p, srm_p=srm, conflicts=conflicts, status=status, reason=reason,
                min_sample=test["min_sample"], minimum_lift=test["minimum_lift"], window_days=test["window_days"],
                cutoff=test["cutoff"], start=test["start"], end=test["end"], guardrails="Unavailable in this dataset")


def cents(value):
    try:
        amount = Decimal(str(value)) * 100
        if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
            raise ValueError
        return int(amount)
    except (InvalidOperation, ValueError):
        raise ValueError("budget amounts must be nonnegative with at most two decimal places") from None


def allocation(scorecard, experiments, params):
    blockers = {test["campaign"]: test["status"] for test in experiments if test["status"] != "Ship"}
    actual = {row["name"]: row for row in scorecard if row["name"] != "Unattributed"}
    if not actual or any(row["spend"] is None for row in actual.values()):
        return dict(error="Complete campaign-level baseline spend is required.")
    amounts = {name: cents(row["spend"]) for name, row in actual.items()}
    total = cents(params.get("budget", sum(amounts.values()) / 100))
    change = float(params.get("cap", 25))
    if not 0 <= change <= 100:
        raise ValueError("change cap must be from 0 to 100 percent")
    limits = json.loads(params.get("bounds", "{}"))
    if not isinstance(limits, dict) or limits.keys() - actual.keys():
        raise ValueError("bounds must identify campaigns in the plan")

    inputs = {}
    for name, current in amounts.items():
        bound = limits.get(name, {})
        if not isinstance(bound, dict) or not bound.keys() <= {"min", "max"}:
            raise ValueError("bounds must specify min and/or max money values")
        delta = math.floor(current * change / 100)
        lower = max(current - delta, cents(bound["min"]) if "min" in bound else 0)
        upper = min(current + delta, cents(bound["max"]) if "max" in bound else current + delta)
        row = actual[name]
        freeze = row["orders"] < 20 or name in blockers
        if freeze:
            lower, upper = max(current, lower), min(current, upper)
        inputs[name] = (current, lower, upper, row["roas"] or 0, freeze)
    if (any(lower > upper for _, lower, upper, _, _ in inputs.values())
            or not sum(item[1] for item in inputs.values()) <= total <= sum(item[2] for item in inputs.values())):
        return dict(error="Target budget is infeasible with these campaign bounds, change caps, and holds.")

    scenarios = []
    for label, (base_factor, expansion_factor) in {
        "Conservative": (.80, .40), "Base": (1, .62), "Optimistic": (1.15, .82),
    }.items():
        proposed = {name: values[1] for name, values in inputs.items()}
        remaining = total - sum(proposed.values())
        tranches = []
        for name, (current, lower, upper, rate, _) in inputs.items():
            if lower < min(upper, current):
                tranches.append((rate * base_factor, name, min(upper, current) - lower))
            if upper > max(lower, current):
                tranches.append((rate * expansion_factor, name, upper - max(lower, current)))
        for _, name, available in sorted(tranches, key=lambda item: (-item[0], item[1])):
            allocated = min(remaining, available)
            proposed[name] += allocated
            remaining -= allocated

        rows = []
        for name, (current, lower, upper, rate, freeze) in inputs.items():
            changed = proposed[name] - current
            projected = rate * (base_factor * min(proposed[name], current) + expansion_factor * max(0, changed))
            reason = ("Experiment " + blockers[name].lower() if name in blockers else "Sparse purchase history") if freeze else (
                "Higher assumed marginal return" if changed > 0 else
                "Lower assumed marginal return" if changed < 0 else "Keep current spend")
            rows.append(dict(campaign=name, current=current / 100, proposed=proposed[name] / 100,
                             change=changed / 100, min=lower / 100, max=upper / 100,
                             bound="Fixed" if lower == upper else "Minimum" if proposed[name] == lower else
                             "Maximum" if proposed[name] == upper else "None",
                             projected_revenue=round(projected / 100, 2),
                             baseline_revenue=round(rate * base_factor * current / 100, 2),
                             action="Scale" if changed > 0 else "Reduce" if changed < 0 else
                             "Investigate" if blockers.get(name) == "Investigate" else "Hold", reason=reason))
        scenarios.append(dict(name=label, rows=rows,
                              projected_revenue=round(sum(row["projected_revenue"] for row in rows), 2),
                              baseline_revenue=round(sum(row["baseline_revenue"] for row in rows), 2)))
    return dict(total=total / 100, current=sum(amounts.values()) / 100, cap=change, scenarios=scenarios,
                assumptions="Last seven observed days, last-touch ROAS, and assumed diminishing marginal returns. Experiments with Hold or Investigate and campaigns under 20 credited orders are fixed. Projections are scenario estimates.")
