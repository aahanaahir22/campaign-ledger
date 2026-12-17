"""Generate a deterministic, synthetic paid-acquisition dataset."""
import json
from datetime import date, timedelta
from pathlib import Path
from random import Random

START = date(2026, 11, 2)
END = START + timedelta(days=28)
DAY = 86_400_000
CAMPAIGNS = {
    "Brand Search": ("Paid Search", 125, 24, .93, .48, .66, 190),
    "Prospecting Social": ("Paid Social", 180, 38, .88, .32, .49, 230),
    "Retargeting Display": ("Display", 150, 18, .90, .49, .58, 140),
    "Discovery Video": ("Video", 55, 5, .78, .29, .52, 38),
}


def dataset():
    rng = Random(1701)
    events, metadata, funnel, spend = [], [], [], []
    visitors = {campaign: [] for campaign in CAMPAIGNS}

    def record(campaign, kind, timestamp, **extra):
        event = dict(event_id=f"evt-{len(events):06}", campaign_id=campaign,
                     event_type=kind, event_time_ms=timestamp)
        events.append(event)
        metadata.append(event | extra)
        return event["event_id"]

    for day in range(28):
        current = START + timedelta(days=day)
        midnight = (current - date(1970, 1, 1)).days * DAY
        for campaign, (channel, impressions, clicks, landing, checkout, buy, cost) in CAMPAIGNS.items():
            spend.append(dict(day=str(current), campaign=campaign, channel=channel,
                              amount_cents=100 * (cost + rng.randrange(-7, 8))))
            for i in range(impressions):
                record(campaign, "impression", midnight + i * 1000,
                       device="Mobile" if i % 3 else "Desktop", geography=("India", "UK", "Singapore")[i % 3])
            for i in range(clicks):
                device = "Mobile" if i % 3 else "Desktop"
                geography = ("India", "UK", "Singapore")[i % 3]
                timestamp = midnight + (3600 + 240 * i + 10 * list(CAMPAIGNS).index(campaign)) * 1000
                visitor = f"v-{day}-{campaign}-{i}"
                if campaign in {"Brand Search", "Retargeting Display"} and day > 0 and i % 4 == 0:
                    visitor = rng.choice(visitors["Prospecting Social"])
                visitors[campaign].append(visitor)
                click = record(campaign, "click", timestamp, visitor=visitor,
                               device=device, geography=geography)
                if rng.random() >= landing:
                    continue
                funnel.append(dict(click=click, stage="Landing visit", timestamp=timestamp + 1000))
                rate = checkout
                if campaign == "Prospecting Social" and device == "Mobile":
                    rate *= .50
                if rng.random() >= rate:
                    continue
                funnel.append(dict(click=click, stage="Checkout start", timestamp=timestamp + 3000))
                if rng.random() < buy:
                    record(campaign, "conversion", timestamp + 6000, visitor=visitor,
                           order=f"order-{click}", customer=visitor, click=click,
                           revenue_cents=100 * rng.randrange(45, 151))
        if day % 7 == 0:
            record("Brand Search", "conversion", midnight + 60_000,
                   order=f"unattributed-{day}", customer=f"anon-{day}", revenue_cents=7000)

    experiments = []
    for name, campaign, counts, outcomes in [
        ("Mobile checkout redesign", "Prospecting Social", (400, 400), (48, 83)),
        ("Video landing creative", "Discovery Video", (55, 55), (7, 9)),
        ("Display offer copy", "Retargeting Display", (260, 140), (34, 27)),
    ]:
        assignments = []
        for variant, count, positives in zip(("Control", "Treatment"), counts, outcomes):
            for unit in range(count):
                assigned = START + timedelta(days=14 + unit % 5)
                assignments.append(dict(unit=f"{variant}-{unit}", variant=variant,
                                        assigned=str(assigned),
                                        purchased=str(assigned + timedelta(days=2)) if unit < positives else None))
        experiments.append(dict(name=name, campaign=campaign, split=.5, min_sample=100,
                                minimum_lift=.02, window_days=7, start=str(START + timedelta(days=14)),
                                end=str(START + timedelta(days=19)), cutoff=str(END), assignments=assignments))

    snapshot = dict(version=1, currency="USD", start=str(START), end=str(END), synthetic=True,
                    complete_customer_history=True, campaigns={key: value[0] for key, value in CAMPAIGNS.items()},
                    events=metadata, funnel=funnel, spend=spend, experiments=experiments)
    return events, snapshot


def generate(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    events, snapshot = dataset()
    (directory / "events.ndjson").write_text("".join(json.dumps(event) + "\n" for event in events))
    (directory / "marketing.json").write_text(json.dumps(snapshot, indent=2) + "\n")
