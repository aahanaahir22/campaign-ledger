# Disk-backed store candidate

Campaign Ledger keeps the single-node C++20 service and the original HTTP and CLI contracts. Existing directories open in v1 mode. An empty store becomes v2 with `campaign-ledger --dir DIR init-v2` or `campaign-ledger-http --dir DIR --disk-index`. The SQLite development package is required to build either mode. Back up before migrating. Docker disables the harness-only process fault and hold hooks at compile time.

## Commit and recovery

The storage writer takes the existing directory lock. An acknowledged event has been written to the active checksummed WAL segment, synced, and committed to a SQLite transaction. The transaction includes canonical payloads by binary event ID, ordered minute counts, and the store identity, WAL generation and applied byte offset. HTTP readers continue to see the previous committed view during the WAL sync. Publication takes the exclusive view guard while SQLite applies the batch. Identical retries sync before success and add zero events. A lost response leaves an uncertain outcome and the client can retry the original IDs.

The database is authoritative for retired generations and the active WAL prefix through the applied position. Startup checks the current segment header against the database identity and generation, checks the position against file bounds, validates the suffix, and repairs an incomplete final frame. It syncs that suffix and applies it in bounded chunks. Completed malformed records in the suffix and missing active segments fail startup. The applied prefix is trusted, and full historical WAL replay requires an independently retained archive. Media corruption in the authoritative index requires restore. The guarantees and tests cover a process kill with the filesystem intact.

Rollover first syncs and publishes an empty successor segment, then syncs its directory, then commits the new generation and initial segment offset in SQLite. The old file is removed only after the generation change commits. Recovery following interrupted deletion uses the selected generation and removes the prior segment if it still exists. A process killed before selecting the successor can reuse that identical empty successor on retry. Directory entries and storage internals assume trusted local operators.

## Resource controls and metrics

HTTP request and queue limits from v1 continue to apply. SQLite uses an 8 MiB page cache target, disabled memory mapping and file-backed temporary storage. Exact event identity retention continues to use disk as the number of unique events grows. A volume reserve check estimates headroom for data growth, rollback journaling and WAL publication. It can reject new work before writing and leaves reads available. External disk activity and filesystem failures during a write can still cause a 503 with an uncertain outcome. The default reserve is 16 MiB and is configurable via `--disk-reserve-bytes`. Size the volume for the index, rollback journal, at most two live WAL segment files during rollover, and any separate backup directories.

`--wal-max-bytes` caps the active WAL segment. A batch that fits an empty segment triggers rollover when the current one cannot fit it. A valid batch larger than an empty segment returns 507. The `/health/read` route reports whether queries can use the committed view. The `/health/ready` route also considers configured WAL capacity. Exported gauges/counters include current active WAL bytes, SQLite index bytes, reclaimed WAL bytes, pending write slots, peak RSS, and request latency. Startup/metrics describe the current node.

## Migrate, protect and restore

Stop the writer before taking the cutover snapshot. The migration acquires the old directory lock while copying. It verifies canonical event and minute-bucket digests against full v1 WAL replay and compares the same digests with the new store. It publishes to a new directory and leaves the original files available for rollback. The existing v1 snapshot is the rollback recovery point. Preserve v2-only events through the canonical export and a separately verified replay if moving back after production writes.

```sh
python scripts/store_tools.py migrate build/campaign-ledger ./v1-data ./v2-data
build/campaign-ledger --dir ./v2-data stats
python scripts/store_tools.py backup build/campaign-ledger ./v2-data ./v2-backup
python scripts/store_tools.py restore build/campaign-ledger ./v2-backup ./v2-restored
```

Backup requires an already recovered, offline v2 directory. If it changes during verification, reopen and checkpoint it first. Restore validates input file hashes, SQLite integrity, the applied position and logical state digests. It publishes a separate destination only after verification.

- On 507, check WAL batch size and volume headroom, then replay the original IDs once the budget allows it.
- On a 503 with uncertain outcome, retain the original payload and inspect health and logs. Restore service from intact storage before retrying.
- On a corrupt index, missing active segment or incompatible format, preserve the failed directory and restore a verified snapshot into a new location. Validate a representative window and replay the client's outstanding requests.
- On cutover failure, restart the old format from the preserved v1 path and use the migration report to diagnose the failed candidate.

## Verification

The CTest disk-store suite covers process kills at nine boundaries, including application WAL sync, SQLite commit, generation publication, and old WAL removal. It checks DuckDB results, exact retries after restore, write rejection with reads still available, migration without source changes and fail-closed behavior on a missing active WAL.

```sh
python scripts/http_benchmark.py build/campaign-ledger-http ./measurements --runs 5 --disk-index \
  --build-description 'Linux, Release, v2 index'
python scripts/disk_capacity.py build/campaign-ledger-http build/campaign-ledger --batches 160
```
