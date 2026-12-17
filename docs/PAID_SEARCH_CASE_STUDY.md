# Where should the next paid-search dollar go?

**Decision:** Test a 10% bid increase on the Transit hotels ad group, wait for recent flexible-stay bookings to mature, and investigate spend from job-seeking queries.

The workbook uses a reproducible synthetic dataset for a fictional travel brand. The initial snapshot is 30 Nov 2026 at 00:00 UTC, with click cohorts from 17–26 Nov. Confirmed booking value is in USD. The $30 CPA benchmark and minimum of 15 mature bookings are portfolio assumptions.

[Download the Excel workbook](../showcase/marketing/data/Campaign_Ledger_Weekly_Budget_Review.xlsx) · [Proposed bid test](PAID_SEARCH_BID_TEST.md) · [Source and reproduction](#reproduce)

| Decision | Search term and UTC click cohort | Spend | Clicks | Bookings | CPA | ROAS |
|---|---|---:|---:|---:|---:|---:|
| Scale by testing | S02, Bangkok hotels near BTS, 17–23 Nov | $700 | 350 | 35 | $20.00 | 6.10× |
| Hold | S03, hotel booking with free cancellation, 24–26 Nov | $520 | 200 | 3 | $173.33 | 0.66× |
| Investigate | S04, Bangkok hotel jobs, 17–23 Nov | $280 | 140 | 0 | N/A | 0.00× |

- **S02.** The mature cohort cleared the 15-booking minimum and came in $10 below the CPA target. Test the bid increase within the existing budget. Reverse it if cost per confirmed booking deteriorates or the test crosses its spend guardrail.
- **S03.** The initial cohort was immature. All seven-day windows had closed by 3 Dec, when the same $520 cohort reached 20 bookings, $26 CPA, and 4.42× ROAS. That qualifies the term for bid review. Confirm booking margin and recent performance before scaling.
- **S04.** Check query-to-ad relevance and booking instrumentation first. If tracking is healthy and the job-seeking intent is confirmed, test a tightly scoped negative keyword. Revisit the conclusion if a tracking fix recovers bookings.

The initial cohort, term, campaign and brand views each total **$2,718 spend, 1,522 clicks, 115 bookings and $14,285 booking value**. **$104** sits in the unclassified bucket because query text is suppressed. The sparse term **S05** returned one booking at $24 CPA and remains below the review minimum. ROAS uses gross booking value and does not establish profitability.

Find **S02, S03 or S04** in **Search Review**, then filter the same key in **Search Cohorts** to see the daily source rows. The three decisions reflect the initial snapshot.

## Reproduce

    python -m marketing.search_review --output demo-output/paid-search
    python -m unittest discover -s tests -p 'search_review.py'

The generator writes **search_delivery.csv** at UTC date, campaign, ad group and term-bucket grain. **search_bookings.csv** stores each unique booking, source row ID, delay and booking value in USD cents. **search_daily.csv** joins aggregated bookings to delivery. **search_report.json** holds the term, campaign and brand summaries.

Each booking is assigned to one synthetic click cohort and measured on calendar days 0 through 6. Day 3 includes days 0 through 2. Each as-of date excludes activity from 00:00 UTC that day. A cohort matures seven calendar days after its click date. All rows had three days of follow-up at the initial snapshot. Fictional brand-name queries are Brand, generic queries are Non-brand, and suppressed terms are Unclassified. This fixture is independent of the existing weekly budget replay.
