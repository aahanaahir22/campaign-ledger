# Campaign Ledger interview walkthrough

**30 seconds.** Campaign Ledger is a C++20 service for campaign event analytics. It keeps writes retryable when a response is lost, and exposes minute-level aggregates. A real process kill after the WAL sync produced an uncertain client outcome. After recovery, the same three events were all duplicates and campaign totals matched independent DuckDB output.

**90 seconds.** Open the [public replay](https://campaign-ledger-replay.vercel.app/). Start at the lost receipt. Open the raw observation to see the process exit. Advance to the query before retry and point out that recovered totals already include the three events. Retry and show zero newly accepted events. Finish on DuckDB and open the fixture.

**Five minutes.** Trace input validation and event ID classification to the single writer. Explain durable log append and the view guard that prevents partial batches from reaching queries. Follow the v2 SQLite transaction that puts the exact event index, minute aggregates and applied log position in the same durable transaction. Sketch what recovery does after a crash on either side. Finish by explaining why startup trusts the index for retired data and why a verified backup is needed if the index is damaged.

| Interview question | Answer to defend |
|---|---|
| Why retry even if the application timed out? | A missing receipt leaves the outcome uncertain. Retry the original IDs and payload. The first valid payload preserves its contribution and changed payloads conflict. |
| What does sync guarantee? | The service acknowledges after its storage commit under the documented filesystem assumptions. The reproducible fault suite covers process kills, including the interval before the client receives the result. |
| Why use SQLite? | It gives one atomic transaction for canonical events, aggregates and applied position. The B-tree stores exact keys on disk. The engineering trade-off is an extra durable operation and slower writes on the measured loopback workload. |
| How is old WAL removed safely? | Sync and publish the empty successor before committing the new active generation, then unlink and sync the directory. Recovery chooses the generation recorded by the authoritative transaction. |
| How did you verify the result independently? | The harness sends synthetic events over real loopback HTTP and compares selected windows with DuckDB. The migration and backup tooling also verifies deterministic event and aggregate digests. |
| Why single-node? | It isolates local commit and recovery so the claims are reproducible. Replica consistency, distributed ordering and failover would require a separate design and test model. |

**Résumé example.** Built a C++20 analytics service with crash-safe, idempotent ingestion. Verified all 21 DuckDB query windows after five injected process crashes and published a no-login replay of the lost-receipt recovery.
