# Real-world clickstream replay

## Verified results (22 December 2026)

The [full external-data workflow](https://github.com/aahanaahir22/campaign-ledger/actions/runs/51053143845) completed successfully using the official UCI archive, with all **165,474 historical click rows** recovered, **545/545** independent SQL query windows matched across 135 observed dates, 100 duplicates identified on retry after an injected process kill, and 165,474 duplicate-only replay events. [Full recorded CI receipt](evidence/uci-clickstream-full.json).

### Local prefix verification

The actual C++20 CLI engine was built and exercised locally using the first 10,000 data rows of the historical [UCI Clickstream Data for Online Shopping](https://doi.org/10.24432/C5QK7X) dataset, retrieved from [a public mirror pinned at fbf534a](https://github.com/jfulch/dsci-551-final-project/blob/fbf534af22605f98caad7246ada89f9c8e9e5b3d/data/e-shop%20clothing%202008.csv). Source blob: `1206864b4af4cf20d27c5d0b7de1f562ab2211fb`. The CSV prefix SHA-256 and counts are in the [recorded receipt](evidence/uci-clickstream-sample.json). The original dataset describes 165,474 historical clicks on an actual online store in 2008; the local run is a prefix, not the complete corpus.

| Check | Observed |
|---|---:|
| Historical click rows ingested | 10,000 |
| Unique events recovered | 10,000 |
| Injected process kill after WAL sync | 1 |
| Duplicate events on interrupted batch retry | 100 |
| Duplicate-only replay (no new events) | 10,000 |
| Day/category and overall queries matching independent SQLite | 21/21 |

Product categories are **campaign proxies**. Each CSV row becomes a click event with a sequential source-row ID. The dataset only supplies dates; midnight UTC anchors the day bucket and is not an observed click timestamp. No impressions or conversions are inferred; CTR is null rather than fabricated. No actual ad attribution, real-time traffic, or customer claim is made. Source session IDs and country values are not retained in ledger input. Crash/retry is controlled but the data are external. The SQLite oracle queries the raw source rows independently of the ledger's generated input and recovery state.

## Reproduce on the full official data

Use the build instructions in README. Download the original archive directly from UCI and extract locally. The automated external-data job does the same and checks the complete row count. No raw source is committed or uploaded as an artifact.

```sh
curl --fail --location -o /tmp/uci-clickstream.zip 'https://archive.ics.uci.edu/static/public/553/clickstream%2Bdata%2Bfor%2Bonline%2Bshopping.zip'
unzip -o /tmp/uci-clickstream.zip -d /tmp/uci-clickstream
python scripts/replay_uci_clickstream.py build/campaign-ledger '/tmp/uci-clickstream/e-shop clothing 2008.csv' --expected-rows 165474 --provenance 'Official UCI archive, dataset 553' --output /tmp/clickstream-replay.json
```

The full-corpus result above is from the successful workflow; the sample receipt separately preserves the local 10,000-row run.

Attribution: *Clickstream Data for Online Shopping* (2019), UCI Machine Learning Repository, DOI 10.24432/C5QK7X, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The dataset's accompanying study is M. Łapczyński and S. Białowąs (2013), *Discovering Patterns of Users’ Behaviour in an E-Shop – Comparison of Consumer Buying Behaviours in Poland and Other European Countries*.

## Independent pilot

Invite 3 consenting ecommerce or marketing operators to run the engine against a permitted, pseudonymized export of their real event stream. Use a fresh isolated data directory per participant. Provide UTC event time, random event ID, campaign alias and actual event type; omit IPs, emails, PII and order details. Confirm input event semantics before calculating CTR. Compare aggregated authored export counts to the ledger and confirm duplicate ingestion does not change totals. Record only source coverage, aggregate counts, differences, task time and voluntary anonymized feedback. Keep input private; no hosted endpoint load or production mutation. The public demo can be used as a guided pilot, but demo views are not live campaign events.

Status: no independent participants or customer traffic have been observed yet.
