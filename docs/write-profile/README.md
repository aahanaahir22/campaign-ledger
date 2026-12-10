# Write path and recovery verification

The source under test is `b6f558f1cc2adcc1620401b411402b2e0b47db9b`, based on v2 PR #4 revision `3d406b27561da98b4ef13ca6e4b068303305bdca`. Pinned v1 is `b98aa97cca23ae0268a8a40cac0d01f140738bb0`. Run artifacts were taken on one Linux executor with GCC 14.2 Release, the same deterministic workload, and the original sync/commit requirements for each engine. The v2 comparisons used the same traced binary, with and without the archived statement-reuse patch enabled. The pinned v1 executable had no phase tracing. Runs are loopback HTTP in a shared executor. Published figures are workload-specific.

## Performance

Five trials per workload per variant. The normal and overload workloads use 30,000 timed input records in 200-record batches and 600 queries, after a 6,000-record warm-up. The rollover test uses the v2 experiment with the active WAL capped at 256 KiB and a fresh directory each trial. The normal rollover runs recorded five rollovers each. The CSV includes p50, p95, p99, throughput, response counts, RSS, disk size, restart and DuckDB checks. Gzip files also include individual request samples.

| Concurrent normal load | Read p95 | Write p95 | Acknowledged events/s | Ready after restart |
|---|---:|---:|---:|---:|
| v1 memory index | 3.64 ms | 12.13 ms | 84,180 | 18.33 ms |
| v2 current | 6.30 ms | 28.89 ms | 26,164 | 7.48 ms |
| v2 lookup reuse experiment | 6.22 ms | 24.88 ms | 30,302 | 5.85 ms |
| v2 experiment with forced rollover | 6.78 ms | 30.14 ms | 25,265 | 6.24 ms |

The current v2 normal run's median write phase times were **11.86 ms** waiting for the serialized writer, **2.74 ms** inside SQLite COMMIT, **0.97 ms** in application WAL sync, and **1.54 ms** for classification and line receipts. These are per-phase medians and do not sum to end-to-end p95. SQLite apply is recorded separately from COMMIT. Publication timing includes both. Volume checks and HTTP transport are included in total latency.

Reusing the prepared event lookup reduced median classification from **1.54 ms to 0.92 ms**. Current and experimental write p95 trial ranges overlap, so the default implementation retains the simpler statement lifecycle. The experiment is reproducible with [the patch](classify-reuse.patch). The normal v2 workloads accepted every timed request. Under overload all 600 reads per trial succeeded; write admission returned 429 under pressure. Every benchmark checked 30 restarted windows with DuckDB. The exact SQLite index continues to consume disk as unique IDs grow.

## Recovery

Cold tests seeded 50,000 events, grew the index to 12.22 MiB, and crossed 49 rollovers. Each row below is the median of five new process starts. Warm trials read copied store files first. Target-file eviction used fsync and POSIX_FADV_DONTNEED on every copied store file. After each restart the harness also compared the SHA-256 of the complete canonical event export against independently serialized input, verifying every expected event ID and payload. The kernel can retain pages. These runs do not represent a host-wide cache flush or a physical reboot.

| Unapplied WAL frames | Cache treatment | Ready (ms) | First query (ms) | Startup recovery (ms) |
|---:|---|---:|---:|---:|
| 0 | warm | 4.455 | 5.036 | 0.589 |
| 0 | file-evicted | 4.524 | 4.915 | 0.650 |
| 25 | warm | 5.090 | 5.520 | 0.814 |
| 25 | file-evicted | 4.930 | 5.406 | 0.901 |
| 950 | warm | 8.641 | 8.996 | 4.110 |
| 950 | file-evicted | 8.292 | 8.757 | 3.899 |

A separate disposable 32 MiB tmpfs returned actual ENOSPC during WAL append after admission. The service returned HTTP 503 with an uncertain result and quarantined queries. Restart recovered **7** complete frames and removed the torn tail. Retrying accepted **88** remaining events, and the next retry returned **95 duplicates**. The 10 acknowledged starter records were all present. A conflicting payload was rejected and all three windows matched DuckDB. The configured reserve test separately returned HTTP 507 and left reads available. This is a real filesystem allocation failure on tmpfs and a process-recovery test. Historical injected fsync EIO is a distinct failure mode.

## Run it

```sh
CAMPAIGN_LEDGER_PROFILE_INGEST=1 python3 scripts/http_benchmark.py build/campaign-ledger-http ./current-runs --runs 5 --disk-index --build-description 'GCC 14.2 Release'
python3 scripts/verify_storage_pressure.py build/campaign-ledger-http
unshare -Urm sh -eu -c '
  volume=$(mktemp -d)
  cleanup() { umount "$volume" && rmdir "$volume"; }
  trap cleanup EXIT
  mount -t tmpfs -o size=32m tmpfs "$volume"
  python3 scripts/verify_storage_pressure.py build/campaign-ledger-http --full-volume "$volume"
'
```

Build pinned v1 and rerun the first benchmark command with its binary and without `--disk-index`. To reproduce the lookup experiment, apply `docs/write-profile/classify-reuse.patch` in a disposable worktree, rebuild, and set `CAMPAIGN_LEDGER_REUSE_CLASSIFY=1` on the benchmark command. Add `--wal-max-bytes 262144` for the forced-rollover variant. The JSON captures and CSVs are linked from the [public evidence page](https://campaign-ledger-replay.vercel.app/technical.html).

- [Pinned v1 samples](v1-runs.json.gz) and [summary](v1-summary.json)
- [Current v2 samples](current-runs.json.gz) and [summary](current-summary.json)
- [Statement-reuse experiment samples](reuse-runs.json.gz) and [summary](reuse-summary.json)
- [Forced-rollover samples](rollover-runs.json.gz) and [summary](rollover-summary.json)
- [Raw archive checksums](SHA256SUMS)
