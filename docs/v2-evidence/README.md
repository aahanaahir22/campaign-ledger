# v2 candidate evidence

These are local Linux loopback measurements. The v1 executable was built from `b98aa97`. The v2 executable was built from the disk-store code in [`7c30f9a`](https://github.com/aahanaahir22/campaign-ledger/commit/7c30f9a3d21baff74471fa95120295ac9db2ba7c). The raw runs and summaries record the selected workload, timings, statuses and environment. v1 ran three trials per mode and v2 ran five. These were separate passes in a shared executor. The table describes this comparison and carries no production latency guarantee.

| Concurrent normal load | v1 memory index | v2 disk index |
|---|---:|---:|
| Read p95 (ms) | 3.01 | 6.69 |
| Successful write p95 (ms) | 9.91 | 33.09 |
| Accepted events per second | 89,351 | 25,279 |
| Restart to ready (ms) | 21.24 | 7.02 |
| Restarted DuckDB windows matched per trial | 30/30 | 30/30 |

The candidate trades an extra durable transaction and the associated write and publication latency for a disk-backed exact index and fast startup with little unmaterialized WAL. All 600 reads per overload run completed successfully on both versions. The v2 median run rejected 141 of 150 submitted writes with 429 under overload. v1 rejected 112. The same clients were used to apply pressure.

In the capacity profile, 160,000 unique IDs produced a 46.8 MB SQLite index at 32.2 MiB peak process RSS. The WAL reclaimed 42.1 MB across the run, the active WAL had 265,032 bytes at the end, and the restored store returned all 160,000 impressions. This fixture uses unusually long synthetic IDs to make index growth visible and it uses a configured 8 MiB SQLite page-cache target. File growth and RSS after each 20,000-event sample are available in [v2-capacity.json](v2-capacity.json).

- [v1 summary](v1-summary.json) and [raw runs](v1-runs.json.gz)
- [v2 summary](v2-summary.json) and [raw runs](v2-runs.json.gz)
- [Capacity, restart and restore](v2-capacity.json)
- [SHA-256 checksums](SHA256SUMS)

## Candidate release checks

Release CTest passed six groups, including nine v2 process kills, exact retry behavior under concurrent submission, torn-tail recovery, corrupt-suffix rejection, migration without changing the original store, and logical equality after backup and restore. TSan passed all six locally. ASan/UBSan needs LeakSanitizer disabled in the ptrace-managed local executor. Hosted Release, ASan/UBSan, TSan and container smoke checks passed on [the candidate workflow run](https://github.com/aahanaahir22/campaign-ledger/actions/runs/48583853263). A follow-up CI step also checks a v2 receipt across container replacement with the same volume.
