"""Generate and summarize a synthetic travel paid-search report with booking lag."""
import argparse
import csv
import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

FIRST = date(2026, 11, 17)
INITIAL = date(2026, 11, 30)  # Exclusive as-of instant, 00:00 UTC.
FOLLOW_UP = date(2026, 12, 3)
WINDOW_DAYS = 7
CPA_TARGET = 30
MIN_BOOKINGS = 15


@dataclass(frozen=True)
class Term:
    key: str
    campaign_id: str
    campaign: str
    group: str
    search_term: str
    segment: str
    start: date
    days: int
    impressions: int
    clicks: int
    spend_cents: int
    booking_cents: int
    bookings_early: int
    bookings_late: int


TERMS = (
    Term("S01", "C01", "Brand Search", "Exact brand", "roamfern hotels", "Brand",
         FIRST, 7, 2200, 500, 55000, 13000, 43, 9),
    Term("S02", "C02", "Bangkok Hotel Search", "Transit hotels", "bangkok hotels near bts", "Non-brand",
         FIRST, 7, 3400, 350, 70000, 12200, 24, 11),
    Term("S03", "C03", "Flexible Stay Search", "Free cancellation", "hotel booking with free cancellation", "Non-brand",
         date(2026, 11, 24), 3, 1900, 200, 52000, 11500, 3, 17),
    Term("S04", "C02", "Bangkok Hotel Search", "Broad travel", "bangkok hotel jobs", "Non-brand",
         FIRST, 7, 2500, 140, 28000, 0, 0, 0),
    Term("S05", "C02", "Bangkok Hotel Search", "Boutique hotels", "small boutique hotel ari bangkok", "Non-brand",
         FIRST, 7, 74, 10, 2400, 15000, 1, 0),
    Term("S06", "C02", "Bangkok Hotel Search", "Unreported", "", "Unclassified",
         FIRST, 7, 800, 52, 10400, 10000, 3, 1),
    Term("S07", "C03", "Flexible Stay Search", "Flexible booking", "flexible hotel booking bangkok", "Non-brand",
         FIRST, 7, 3400, 270, 54000, 11800, 16, 4),
)


def distribute(total, days, offset):
    base, extra = divmod(total, days)
    return base + int(offset < extra)


def fixture():
    """One row per campaign, ad group, query bucket and UTC click date."""
    rows, bookings = [], []
    for term in TERMS:
        for offset in range(term.days):
            click_date = term.start + timedelta(days=offset)
            row_id = f"{term.key}-{click_date.isoformat()}"
            rows.append(dict(row_id=row_id, term_key=term.key, click_date=str(click_date),
                             campaign_id=term.campaign_id, campaign=term.campaign, ad_group=term.group,
                             search_term=term.search_term, segment=term.segment,
                             impressions=distribute(term.impressions, term.days, offset),
                             clicks=distribute(term.clicks, term.days, offset),
                             spend_cents=distribute(term.spend_cents, term.days, offset)))
            for delay, total in ((2, term.bookings_early), (6, term.bookings_late)):
                for index in range(distribute(total, term.days, offset)):
                    bookings.append(dict(booking_id=f"{row_id}-{delay}-{index}", row_id=row_id,
                                         delay_days=delay, value_cents=term.booking_cents))
    return rows, bookings


def report(rows, bookings):
    """Aggregate bookings by cohort before joining so delivery is counted once."""
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE delivery(row_id TEXT PRIMARY KEY, term_key TEXT, click_date TEXT,
                campaign_id TEXT, campaign TEXT, ad_group TEXT, search_term TEXT, segment TEXT,
                impressions INTEGER, clicks INTEGER, spend_cents INTEGER);
            CREATE TABLE bookings(booking_id TEXT PRIMARY KEY, row_id TEXT REFERENCES delivery(row_id),
                delay_days INTEGER CHECK(delay_days >= 0 AND delay_days < 7), value_cents INTEGER);
        """)
        db.executemany("INSERT INTO delivery VALUES (:row_id,:term_key,:click_date,:campaign_id,:campaign,"
                       ":ad_group,:search_term,:segment,:impressions,:clicks,:spend_cents)", rows)
        db.executemany("INSERT INTO bookings VALUES (:booking_id,:row_id,:delay_days,:value_cents)", bookings)
        sql = """
            WITH observed AS (
                SELECT b.row_id,
                    SUM(b.delay_days < 3) AS bookings_d3,
                    SUM(CASE WHEN date(d.click_date, '+' || b.delay_days || ' days') < :initial
                        THEN 1 ELSE 0 END) AS bookings_initial,
                    SUM(CASE WHEN date(d.click_date, '+' || b.delay_days || ' days') < :initial
                        THEN b.value_cents ELSE 0 END) AS value_initial_cents,
                    SUM(CASE WHEN date(d.click_date, '+' || b.delay_days || ' days') < :follow_up
                        THEN 1 ELSE 0 END) AS bookings_final,
                    SUM(CASE WHEN date(d.click_date, '+' || b.delay_days || ' days') < :follow_up
                        THEN b.value_cents ELSE 0 END) AS value_final_cents
                FROM bookings b JOIN delivery d ON d.row_id = b.row_id
                GROUP BY b.row_id
            )
            SELECT d.*, date(d.click_date, '+7 days') AS mature_date,
                CASE WHEN date(d.click_date, '+7 days') <= :initial THEN 'Mature' ELSE 'Immature' END AS maturity,
                coalesce(o.bookings_d3,0) AS bookings_d3,
                coalesce(o.bookings_initial,0) AS bookings_initial,
                coalesce(o.value_initial_cents,0) AS value_initial_cents,
                coalesce(o.bookings_final,0) AS bookings_final,
                coalesce(o.value_final_cents,0) AS value_final_cents
            FROM delivery d LEFT JOIN observed o USING (row_id)
            ORDER BY term_key, click_date
        """
        daily = [dict(row) for row in db.execute(sql, {"initial": str(INITIAL), "follow_up": str(FOLLOW_UP)})]
    return daily


def metrics(spend_cents, clicks, impressions, conversions, value_cents):
    return {
        "cpa": spend_cents / 100 / conversions if spend_cents is not None and conversions else None,
        "roas": value_cents / spend_cents if value_cents is not None and spend_cents else None,
        "ctr": clicks / impressions if impressions else None,
        "cpc": spend_cents / 100 / clicks if spend_cents is not None and clicks else None,
    }


def summarize(daily, key):
    groups = {}
    fields = ("spend_cents", "impressions", "clicks", "bookings_initial", "value_initial_cents",
              "bookings_d3", "bookings_final", "value_final_cents")
    for row in daily:
        groups.setdefault(row[key], []).append(row)
    summary = {}
    for name, members in groups.items():
        totals = {field: sum(row[field] for row in members) for field in fields}
        summary[name] = totals | metrics(totals["spend_cents"], totals["clicks"], totals["impressions"],
                                         totals["bookings_initial"], totals["value_initial_cents"])
    return summary


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows, bookings = fixture()
    daily = report(rows, bookings)
    write_csv(args.output / "search_delivery.csv", rows)
    write_csv(args.output / "search_bookings.csv", bookings)
    write_csv(args.output / "search_daily.csv", daily)
    payload = dict(daily=daily, terms=[asdict(term) for term in TERMS],
                   term_summary=summarize(daily, "term_key"), campaign_summary=summarize(daily, "campaign"),
                   brand_summary=summarize(daily, "segment"), as_of=str(INITIAL), follow_up=str(FOLLOW_UP),
                   target=CPA_TARGET, minimum=MIN_BOOKINGS)
    (args.output / "search_report.json").write_text(json.dumps(payload, default=str, indent=2) + "\n")


if __name__ == "__main__":
    main()
