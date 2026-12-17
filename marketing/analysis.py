"""Read-only SQL projections over the engine's committed event export."""
import json
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from .planning import allocation, experiment_results

SQL = Path(__file__).with_name("sql")
DAY = 86_400_000
MODELS = ("first", "last", "linear")
DIMENSIONS = ("campaign", "channel", "device", "geography")
UNKNOWN = "Unknown"
UNATTRIBUTED = "Unattributed"
SCORECARD = (SQL / "scorecard.sql").read_text()
FUNNEL = (SQL / "funnel.sql").read_text()
BASE_FIELDS = ("event_id", "campaign_id", "event_type", "event_time_ms")


def event_day(timestamp):
    return str(date(1970, 1, 1) + timedelta(days=timestamp // DAY))


def tick(event):
    return event["event_time_ms"], event["event_id"]


class Analysis:
    def __init__(self, engine_export, companion):
        self.source = companion
        self.start = date.fromisoformat(companion["start"])
        self.end = date.fromisoformat(companion["end"])
        if companion["version"] != 1 or self.start >= self.end:
            raise ValueError("expected a v1 companion dataset with valid dates")
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.campaigns = companion["campaigns"]
        self.lookback_days = 7
        self.spend_dimensions = tuple(companion.get("spend_dimensions", []))
        if tuple(sorted(set(self.spend_dimensions))) != tuple(sorted(self.spend_dimensions)) or any(
                key not in {"device", "geography"} for key in self.spend_dimensions):
            raise ValueError("spend dimensions may include device and geography once each")
        if self.source["currency"] != "USD":
            raise ValueError("the reporting schema currently accepts USD only")
        self._build(engine_export)

    def _build(self, engine_export):
        meta = {}
        for row in self.source["events"]:
            if row["event_id"] in meta:
                raise ValueError("duplicate companion event ID")
            meta[row["event_id"]] = row
        events = {}
        for line in engine_export:
            event = json.loads(line)
            matched = meta.get(event["event_id"])
            if matched and any(matched[key] != event[key] for key in BASE_FIELDS):
                raise ValueError(f"companion payload conflict for {event['event_id']}")
            if event["event_id"] in events:
                raise ValueError("engine export must contain unique event IDs")
            events[event["event_id"]] = matched or event

        self.db.executescript("""
        CREATE TABLE facts(day, campaign, channel, device, geography, model, impressions,
            clicks, orders, acquisitions, revenue_cents, spend_cents, spend_missing);
        CREATE TABLE journeys(day, campaign, channel, device, geography, identified,
            landed, checkout, purchased);
        """)
        spend_rows = {}
        for entry in self.source["spend"]:
            day, campaign, channel = (entry[key] for key in ("day", "campaign", "channel"))
            date.fromisoformat(day)
            amount = entry["amount_cents"]
            grain = tuple(entry[key] for key in self.spend_dimensions)
            spend_key = (day, campaign, *grain)
            if spend_key in spend_rows or channel != self.campaigns.get(campaign):
                raise ValueError("spend must have unique day/campaign keys with matching channels")
            if type(amount) is not int or amount < 0:
                raise ValueError("spend must be nonnegative integer cents")
            spend_rows[spend_key] = amount

        def has_spend(day, dims):
            dimensions = dict(zip(DIMENSIONS, dims))
            key = (day, dims[0], *(dimensions[axis] for axis in self.spend_dimensions))
            return key in spend_rows

        facts, journeys, paths = [], {}, defaultdict(list)
        orders, observed = {}, []
        stages = defaultdict(dict)
        for stage in self.source["funnel"]:
            if stage["stage"] not in {"Landing visit", "Checkout start"}:
                raise ValueError("unknown funnel stage")
            stages[stage["click"]].setdefault(stage["stage"], []).append(stage["timestamp"])
        for event in sorted(events.values(), key=tick):
            kind = event["event_type"]
            day = event_day(event["event_time_ms"])
            dims = self._dimensions(event)
            if kind in ("click", "impression"):
                facts.append((day, *dims, "", int(kind == "impression"), int(kind == "click"),
                              0, 0, 0, None, int(not has_spend(day, dims))))
            if kind == "click":
                if event.get("visitor"):
                    paths[event["visitor"]].append(event)
                ts = event["event_time_ms"]
                checkpoints = stages[event["event_id"]]
                landing = min((time for time in checkpoints.get("Landing visit", [])
                               if ts < time <= ts + DAY), default=None)
                checkout = min((time for time in checkpoints.get("Checkout start", [])
                                if landing is not None and landing < time <= ts + DAY), default=None)
                journeys[event["event_id"]] = (day, *dims, bool(event.get("visitor")), landing, checkout)
            if kind == "conversion":
                if event.get("order"):
                    if type(event.get("revenue_cents")) is not int or event["revenue_cents"] < 0:
                        raise ValueError("purchase revenue must be nonnegative integer cents")
                    orders.setdefault(event["order"], event)
                else:
                    observed.append(event)

        self.observed = [(event_day(event["event_time_ms"]), *self._dimensions(event))
                         for event in (*orders.values(), *observed)]
        customers, completed = set(), set()
        self.coverage = dict(committed_events=len(events), joined_events=sum(key in meta for key in events),
                             recognized_orders=len(orders), legacy_conversions=len(observed),
                             pending_companion_events=len(meta.keys() - events.keys()))
        self.sample = None
        for order in orders.values():
            ts = order["event_time_ms"]
            day = event_day(ts)
            customer = order.get("customer")
            new = bool(customer and customer not in customers)
            if customer:
                customers.add(customer)
            click = events.get(order.get("click"))
            journey = journeys.get(order.get("click"))
            if journey and journey[-1] is not None and journey[-1] < ts <= click["event_time_ms"] + DAY:
                if click.get("visitor") and click["visitor"] == order.get("visitor"):
                    completed.add(click["event_id"])

            eligible = [touch for touch in paths.get(order.get("visitor"), [])
                        if ts - self.lookback_days * DAY <= touch["event_time_ms"] < ts]
            models = dict(first=eligible[:1], last=eligible[-1:], linear=eligible)
            if self.sample is None and len({touch["campaign_id"] for touch in eligible}) >= 2:
                self.sample = dict(order=order["order"], day=day,
                                   touches=[dict(campaign=t["campaign_id"], day=event_day(t["event_time_ms"]))
                                            for t in eligible])
            for model, touches in models.items():
                for touch in touches or [None]:
                    dims = self._dimensions(touch) if touch else (UNATTRIBUTED, UNKNOWN, UNKNOWN, UNKNOWN)
                    weight = 1 / max(1, len(touches))
                    acquisition = weight if new and touch else 0
                    facts.append((day, *dims, model, 0, 0, weight, acquisition,
                                  order["revenue_cents"] * weight, None,
                                  int(touch is not None and not has_spend(day, dims))))

        for (day, campaign, *grain), amount in spend_rows.items():
            axes = dict(zip(self.spend_dimensions, grain))
            facts.append((day, campaign, self.campaigns[campaign], axes.get("device", UNKNOWN),
                          axes.get("geography", UNKNOWN),
                          "", 0, 0, 0, 0, 0, amount, 0))

        self.db.executemany("INSERT INTO facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", facts)
        self.db.executemany("INSERT INTO journeys VALUES(?,?,?,?,?,?,?,?,?)", [
            (*row[:-2], row[-2] is not None, row[-1] is not None, key in completed)
            for key, row in journeys.items()
        ])
        self.customer_history = bool(self.source.get("complete_customer_history") and
                                     not observed and all(order.get("customer") for order in orders.values()))
        self.experiments = experiment_results(self.db, self.source["experiments"])

    def _dimensions(self, event):
        campaign = event["campaign_id"]
        return (campaign, self.campaigns.get(campaign, UNKNOWN),
                event.get("device") or UNKNOWN, event.get("geography") or UNKNOWN)

    def filters(self, params):
        model = params.get("model", "last")
        start = date.fromisoformat(params.get("start", str(self.end - timedelta(days=14))))
        end = date.fromisoformat(params.get("end", str(self.end)))
        if model not in MODELS or not self.start <= start < end <= self.end:
            raise ValueError("choose a valid date range within the dataset and an attribution model")
        return dict(start=str(start), end=str(end), model=model,
                    **{key: params.get(key, "") for key in DIMENSIONS})

    def scorecard(self, filters, grouping):
        rows = [dict(row) for row in self.db.execute(SCORECARD, filters | dict(grouping=grouping))]
        unsupported = any((grouping == axis or filters[axis]) and axis not in self.spend_dimensions
                          for axis in ("device", "geography"))
        for row in rows:
            if row["spend_missing"] or unsupported:
                for key in ("spend", "cpc", "cpm", "cpa", "cac", "roas"):
                    row[key] = None
            if not self.customer_history:
                row["cac"] = row["acquisitions"] = None
        return [row for row in rows if row["name"] != UNKNOWN or row["impressions"] or row["clicks"]
                or row["orders"] or not unsupported]

    def funnel(self, filters):
        raw = dict(self.db.execute(FUNNEL, filters).fetchone())
        stages = []
        previous = None
        for label, key in (("Ad click", "clicks"), ("Landing visit", "landed"),
                           ("Checkout start", "checkout"), ("Purchase", "purchased")):
            count = raw[key]
            stages.append(dict(stage=label, count=count, loss=previous - count if previous is not None else None,
                               rate=count / previous if previous else None,
                               drop_off=1 - count / previous if previous else None))
            previous = count
        return dict(stages=stages, identified=raw["identified"], clicks=raw["clicks"],
                    conversion=raw["purchased"] / raw["clicks"] if raw["clicks"] else None)

    def report(self, params):
        filters = self.filters(params)
        start, end = map(date.fromisoformat, (filters["start"], filters["end"]))
        prior = filters | dict(start=str(start - (end - start)), end=str(start))
        previous = self.scorecard(prior, "total") if date.fromisoformat(prior["start"]) >= self.start else []
        options = {}
        for key in DIMENSIONS:
            options[key] = [row[0] for row in self.db.execute(
                f"SELECT DISTINCT {key} FROM facts WHERE spend_cents IS NULL ORDER BY 1")]
        scorecard = self.scorecard(filters, "campaign")
        funnel_groups = [
            dict(dimension=key, segment=value, **self.funnel(filters | {key: value}))
            for key in DIMENSIONS for value in ([filters[key]] if filters[key] else options[key])
            if value != UNATTRIBUTED
        ]
        comparison = [row | dict(model=model) for model in MODELS
                      for row in self.scorecard(filters | dict(model=model), "campaign")]
        reconciliations = [{key: row[key] for key in ("model", "name", "orders", "revenue")}
                           for row in comparison]
        observed = sum(filters["start"] <= row[0] < filters["end"] and
                       all(not filters[key] or filters[key] == value for key, value in zip(DIMENSIONS, row[1:]))
                       for row in self.observed)
        relevant_tests = [result for result in self.experiments
                          if (not filters["campaign"] or result["campaign"] == filters["campaign"])
                          and (not filters["channel"] or self.campaigns[result["campaign"]] == filters["channel"])]
        plan = self.plan(params) if not (filters["device"] or filters["geography"]) else None
        return dict(version=1, filters=filters, options=options, sample=self.sample,
                    budget=plan, source=dict(currency="USD", synthetic=self.source["synthetic"],
                    start=str(self.start), end=str(self.end), lookback_days=self.lookback_days),
                    coverage=self.coverage | dict(observed_conversions=observed),
                    summary=(self.scorecard(filters, "total") or [{}])[0], previous=(previous or [None])[0],
                    previous_range=dict(start=prior["start"], end=prior["end"]) if previous else None,
                    campaigns=scorecard, channels=self.scorecard(filters, "channel"),
                    devices=self.scorecard(filters, "device"), geographies=self.scorecard(filters, "geography"),
                    trend=self.scorecard(filters, "day"), attribution=comparison, reconciliation=reconciliations,
                    funnel=self.funnel(filters), funnel_groups=funnel_groups, experiments=relevant_tests)

    def plan(self, params):
        selection = {key: params[key] for key in ("campaign", "channel") if params.get(key)}
        end = self.end
        if (self.end - self.start).days < 7:
            return dict(error="The budget model requires seven baseline days.")
        historical = self.filters(selection | dict(start=str(end - timedelta(days=7)), end=str(end)))
        rows = self.scorecard(historical, "campaign")
        return allocation(rows, self.experiments, params) | dict(
            baseline=dict(start=historical["start"], end=historical["end"]))
