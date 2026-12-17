# Campaign Ledger performance marketing

## Run and verify

After building the existing C++ CLI using the root README:

```sh
python -m pip install -r marketing/requirements.txt
python -m marketing serve --seed
python tests/marketing_integration.py build/campaign-ledger
```

The serve command is foreground. Run the integration suite in a second terminal. The
dashboard downloads a workbook built from the same report request. The local HTTP
adapter binds to localhost and reads a fresh engine export per request. A competing
writer can cause a temporary busy response under the engine's data-directory lock.
The adapter is intended for local review and the committed-event snapshot workflow.

## Hosted demo

The hosted dashboard runs the same Python and SQLite report code over the deterministic
demo input. The local CLI and HTTP adapter still read events exported from the C++
ledger. The hosted function regenerates the synthetic event input in memory and
supports date and segment filters, attribution, budget scenarios and XLSX exports.
Budget scenarios always show their seven-day baseline and use campaign-level spend.
The paid-search workbook and case study use a separate synthetic search dataset.

To assemble the deployment directory, run
`python deployment/marketing/stage.py /path/to/new-output`. Deploy that directory
to Vercel. The staging command retains the recovery showcase and adds the reporting
function, Python package and SQL dependencies. A plain static preview fallback can
display the saved figures when no report API is available.


```sh
python -m marketing report --seed --filters '{"model":"linear","campaign":"Prospecting Social"}'
python -m marketing replay --seed
python -m http.server 8081 --directory showcase
```

The offline replay at `http://127.0.0.1:8081/marketing/` switches attribution
models and downloads matching recorded workbooks. Changing dates, segments, or
budget controls requires the local SQL server. Rebuild captured assets with
`python -m marketing replay --seed` after changing semantics or the fixture.

```mermaid
flowchart LR
  A["C++ ingest"] --> B["Committed export"]
  C["Marketing companion"] --> D["SQL reports"]
  B --> D
  D --> E["Dashboard and Excel"]
  D --> F["Recorded replay"]
```

## Source contracts

| Source | Grain and rules |
|---|---|
| Core engine | Existing four-field event envelope. Stable event IDs and original first-wins replay behavior |
| Companion `events` | One entry per event ID, repeating the four engine fields. The join uses the committed export and rejects mismatched envelopes. Metadata for events absent from the export remains pending |
| Funnel | Landing and checkout observations keyed to a committed click. A purchase links via click ID and matching privacy-safe visitor ID |
| Spend | Integer USD cents per UTC date and campaign. Optionally declare `spend_dimensions` as a list containing `device` and/or `geography`; spend must then have the corresponding dimensions on every row |
| Purchases | First accepted event per order ID in timestamp / event-ID order. Revenue is integer cents. For customer acquisition credit, set `complete_customer_history` only when the input contains the actual purchase history for tracked customers |
| Experiments | Fixed assignment cohorts and per-unit outcomes in the companion file. Only units with complete outcome windows enter the outcome analysis |

For an existing store, stop its writer before creating a consistent export or
serving reports under the data directory lock. Start the dashboard with
`python -m marketing serve --ledger-dir /path/to/ledger --companion /path/to/marketing.json`.
The seed workflow emits an example companion at
`demo-output/marketing/marketing.json`. Supply privacy-safe IDs and validate
companion access with the same care as source marketing data. Use separate
stable snapshots for multiple currencies.

Spend is recorded on the spend date. Impressions and clicks use their event
dates. Purchase credit and revenue use the conversion date. Funnel stages are
cohorted by click date and may complete within 24 hours. The date range is
inclusive at the start and exclusive at the end. Late-arriving engine records
in the reporting period are incorporated on the next report build after their
metadata is available. The companion file is read at local server startup.

Missing spend withholds spend-derived metrics for the affected rollup. A source
can provide zero spend explicitly. Segment ROAS and CAC require corresponding
spend coverage. Purchase records lacking an order/revenue companion contribute
to observed conversion counts and legacy coverage, and are excluded from
purchase credit and revenue. Unknown segment labels and unattributed purchases
are visible. Missing customer history withholds CAC.

## Metric and model details

- Run `python -m marketing report --filters '{...}'` for the parameterized SQL
  outputs. Queries in `marketing/sql` cover campaign, channel, device, geography,
  daily totals, funnel stages, and experiment assignments. Attribution is
  materialized in the SQL facts before aggregation. The workbook exports these
  reports, attribution reconciliation, and scenario allocations.
- First, last, and linear attribution use a seven-day click lookback before the
  conversion. A click at the conversion timestamp is ineligible. Ties among
  eligible touchpoints break by event ID. Revenue credits can be fractional cents
  internally and reconcile within floating-point tolerance. Paid ROAS excludes
  the unattributed bucket. The click-to-purchase ratio uses conversion-period
  credit divided by click-period volume; use the linked funnel for cohort conversion.
- Experiment decisions use an intent-to-treat analysis over mature randomized
  units, a two-sided Fisher exact test, a Newcombe-Wilson 95% interval for
  absolute lift, and an exact binomial assignment ratio check at p < .01. The
  rollout rule requires p < .05 and a lower interval bound meeting the predefined
  business threshold. Guardrail outcomes are unavailable in the synthetic fixture.
- Budget planning uses the last seven dataset days and last-touch ROAS. It
  allocates integer cents in descending order of assumed marginal revenue across
  two tranches per campaign, subject to bounds, change cap and experiment holds.
  Conservative, base and optimistic multipliers are assumptions and support
  sensitivity analysis. They are not fitted ad-response curves or evidence of
  incremental revenue.

## Verified evidence

The seeded run processed 17,132 committed engine events. The default 14-day
window reconciled 226 purchases and $21,947 of total purchase revenue under each
attribution model. Two purchases totaling $140 were unattributed. Last-touch
media spend was $8,414 and paid ROAS was 2.59×. The marketing integration suite
checks the independent arithmetic, SQL and Excel parity, and a real process
kill and retry after checkpointing. These are results from synthetic test data.
