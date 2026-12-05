# v1.1 verification

## v1.0 baseline

The baseline is GitHub commit
[`b98aa97cca23ae0268a8a40cac0d01f140738bb0`](https://github.com/aahanaahir22/campaign-ledger/commit/b98aa97cca23ae0268a8a40cac0d01f140738bb0),
tree `186f57b0d997b5789d5ef9e1e3b79f8612dbed0f`. The v1.0 release ZIP and
two documentation files from the pinned GitHub revision reproduced the
entire Git tree. Each file matched its expected Git blob SHA. The commit
remains the parent and rollback reference for this review.

From a checkout of that revision with Python dependencies installed:

```sh
cmake -S . -B build-v1 -DCMAKE_BUILD_TYPE=Release
cmake --build build-v1 --parallel 2
ctest --test-dir build-v1 --output-on-failure
python scripts/http_demo.py build-v1/campaign-ledger-http --output v1-crash
python scripts/http_benchmark.py build-v1/campaign-ledger-http v1-http --runs 3 \
  --build-description 'GCC 14.2.0 Release'
```

The run used Debian 13, Linux 6.18.64 x86-64, GCC 14.2.0, CMake 4.5.1,
Python 3.12.16, DuckDB 2.0.1, and ext4. The CMake Release compiler flags
include `-O3 -DNDEBUG`. CPU and filesystem options are in the
[summary](v1.1/v1-http-rerun.json). All five CTest groups passed.
The HTTP crash demo matched all 21 DuckDB windows after five SIGKILL cases.
The [original report](HTTP_BENCHMARKS.md) measured normal-load query p95
of 12.92 ms with serialized reads and 5.42 ms with concurrent reads. This
rerun measured 8.16 ms and 4.30 ms, respectively. Each of the nine runs
verified 30 recovered query windows. All 600 queries per overload run
succeeded, with a median 114 writes rejected with HTTP 429.
[Raw baseline observations](v1.1/v1-http-rerun-raw.json.gz)

## Checkpoint memory

The focused profile replays one identical WAL into a fresh process for
each sample, waits for readiness, reads Linux `VmHWM`, requests a
checkpoint, waits for it to finish, and reads `VmHWM` again. The WAL
contained 459,786 unique events from 500,000 inputs. v1.0 built the entire
payload and copied it into the final output buffer. It added approximately
44 MiB of peak RSS in each trial around a roughly 20 MiB checkpoint. v1.1
writes the same bytes incrementally using a 64 KiB flush threshold.

| Median of three identical-fixture trials | v1.0 | v1.1 |
|---|---:|---:|
| Incremental peak RSS (KiB) | 44,776 | 404 |
| Process peak RSS after checkpoint (KiB) | 112,196 | 67,832 |
| Checkpoint file bytes | 20,983,004 | 20,983,004 |
| Checkpoint duration (ms) | 287.65 | 216.66 |

Checkpoint durations varied across runs. The memory comparison is the
release result. Restart still loads the full checkpoint, and the
process continues to retain the exact event-ID index and full WAL.

```sh
python scripts/checkpoint_profile.py prepare build-v1/campaign-ledger checkpoint-fixture
python scripts/checkpoint_profile.py measure build-v1/campaign-ledger-http checkpoint-fixture checkpoint-v1
python scripts/checkpoint_profile.py measure build-v11/campaign-ledger-http checkpoint-fixture checkpoint-v11
cp -r checkpoint-fixture/source store-v1
cp -r checkpoint-fixture/source store-v11
build-v1/campaign-ledger --dir store-v1 checkpoint
build-v11/campaign-ledger --dir store-v11 checkpoint
cmp store-v1/checkpoint.bin store-v11/checkpoint.bin
build-v1/campaign-ledger --dir store-v11 stats
build-v11/campaign-ledger --dir store-v1 stats
```

Both CLI versions opened the other version's checkpoint and reported
459,786 events across 113,469 buckets. `cmp` passed. The raw individual
samples are available for [v1.0](v1.1/checkpoint-v1.json) and
[v1.1](v1.1/checkpoint-v1.1.json). WAL identities are generated per store.
The byte comparison uses copies of one shared WAL.

## Failure and compatibility checks

The v1.1 HTTP demo pauses the second batch before sync. The concurrent query
returned HTTP 200 with the previous committed snapshot and matched DuckDB
for the initial input. The writer resumed, synced, and was killed before
sending its response. Retrying the synced input added zero new events. After
the five crash cases, 21 of 21 final windows matched DuckDB. See the
[HTTP capture](v1.1/http-capture.json).

CTest covers admission rejection with HTTP 429, storage quota rejection
with HTTP 507, backup and restore, checkpoint-format compatibility, and
corruption handling. The v1.1 regression test uses a multi-chunk checkpoint,
verifies the CRC with Python's zlib, restores the backup, and verifies
duplicate and conflicting IDs against the original DuckDB totals. The
rollback procedure is documented in [Operations](OPERATIONS.md#format-and-rollback).

A separate rollback drill backed up the 500,000-input fixture with the v1.1
CLI and restored it with the v1.0 CLI. The v1.0 HTTP service then returned
the same counts as DuckDB on all 80 windows and distinguished an identical
retry from a conflicting payload. [Rollback capture](v1.1/large-rollback.json)

Run ThreadSanitizer and AddressSanitizer/UndefinedBehaviorSanitizer using
the commands in [v1.0 verification](V1_VERIFICATION.md#release-checks).
LeakSanitizer hit its ptrace restriction locally. The local ASan/UBSan
rerun used `detect_leaks=0`. CI retains normal leak checking.

## Sustained HTTP workload

From the candidate checkout with pinned Python dependencies installed,
build the baseline and candidate separately, then run the same harness
with fresh output directories.

```sh
git worktree add --detach ../campaign-ledger-v1 b98aa97cca23ae0268a8a40cac0d01f140738bb0
cmake -S ../campaign-ledger-v1 -B build-v1 -DCMAKE_BUILD_TYPE=Release
cmake --build build-v1 --parallel 2
cmake -S . -B build-v11 -DCMAKE_BUILD_TYPE=Release
cmake --build build-v11 --parallel 2
```

```sh
python scripts/sustained.py build-v1/campaign-ledger-http sustained-v1 \
  --revision b98aa97cca23ae0268a8a40cac0d01f140738bb0 \
  --build-description 'GCC 14.2.0 C++20 Release (-O3 -DNDEBUG)'
python scripts/sustained.py build-v11/campaign-ledger-http sustained-v11 \
  --revision "$(git rev-parse HEAD)" \
  --build-description 'GCC 14.2.0 C++20 Release (-O3 -DNDEBUG)'
```

The paced section runs for 30 minutes of offered traffic across six epochs.
Each epoch includes a checkpoint and mixes 5-minute, 60-minute, and full
range queries. The process restarts between epochs three and four. Replay of a
previous batch verifies duplicate delivery across that boundary. The
separate capacity check rejects a full batch before it would exceed a test
WAL limit, then verifies that the preceding successful batch can still be
retried. The harness compares 80 recovered windows with DuckDB and records
raw timings, status counts, checkpoint durations, and time-series storage
and memory samples.

### Measured 30-minute runs

Both binaries ran the same paced inputs on the same nine-CPU Linux environment.
The benchmark sessions overlapped in wall time and shared storage. The timed
HTTP and checkpoint observations describe the measured operating envelope.
The repeated, identical-WAL profile above isolates the checkpoint memory change.

| Sustained workload metric | v1.0 | v1.1 |
|---|---:|---:|
| Successful reads | 36,000 | 36,000 |
| Admitted writes / offered writes | 9,000 / 9,000 | 9,000 / 9,000 |
| Accepted events | 1,655,186 | 1,655,186 |
| Accepted events per paced second | 919.5 | 919.5 |
| Duplicate records | 144,814 | 144,814 |
| Query p50 / p95 / p99 (ms) | 0.75 / 3.56 / 9.60 | 0.76 / 3.58 / 10.33 |
| Write p50 / p95 / p99 (ms) | 4.42 / 8.70 / 23.07 | 4.43 / 9.13 / 25.47 |
| Peak RSS during paced traffic (MiB) | 357.64 | 225.21 |
| Final WAL size (MiB) | 76.76 | 76.76 |
| Last published checkpoint size (MiB) | 57.80 | 57.80 |
| First / last checkpoint (ms) | 106.70 / 863.43 | 98.42 / 673.18 |
| Midpoint restart to readiness (ms) | 335.27 | 415.11 |
| Final restart to readiness (ms) | 1114.48 | 1035.65 |
| Query windows matching DuckDB after final restart | 80 / 80 | 80 / 80 |

v1.1's observed write p99 was 2.40 ms higher and midpoint readiness was
79.84 ms slower. These timings came from one sustained run per version.
The profile result measures checkpoint memory separately.

The sustained workload finished under the default WAL quota. In the separate
16,000-byte quota checks, both versions returned HTTP 507 for the excess batch
without changing the previous query result or WAL length. Both accepted the
duplicate-only replay and reported all 200 records as duplicates. The exact
ID index and retained WAL continue to grow with input size. These tests
exercised process restart and the configured WAL quota on a single node.

- v1.0 [summary](v1.1/sustained-v1.0.json) and [raw timings, resources, and oracle data](v1.1/sustained-v1.0-raw.json.gz).
- v1.1 [summary](v1.1/sustained-v1.1.json) and [raw timings, resources, and oracle data](v1.1/sustained-v1.1-raw.json.gz).
- The candidate binary was built from [`9398e22`](https://github.com/aahanaahir22/campaign-ledger/commit/9398e22a6006b44820826b7c0fdc5075b55a51cf).
  The candidate summary records its checkpoint source's Git blob ID.

## Public replay and local verification

The [public replay](https://campaign-ledger-sepia.vercel.app/) loaded in a fresh
Chromium context without credentials at a 390-pixel viewport. The test opened
all six replay stages, selected the missing-campaign comparison, selected the
overload benchmark, and fetched the raw public capture. There were no script
errors or horizontal overflow. The previous deployment remains available as
a Vercel rollback point.

Local Release, ASan/UBSan with leak checking disabled, and TSan each passed
all five CTest groups. `./scripts/verify-release.sh` also built a clean Release
and repeated the real HTTP crash-and-retry run. The [implementation CI
run](https://github.com/aahanaahir22/campaign-ledger/actions/runs/47534320137)
also passed Release, default ASan/UBSan, TSan, and the Docker smoke test.
