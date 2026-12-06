# Campaign Ledger v1.1 release validation

The Linux Release build passed the full test suite, the HTTP crash demo, two automated verification tracks, and a 30-second paced workload. The checks found zero confirmed release blockers and required no engine changes. Peer review is pending.

The starting revision was `1fc444e6428a52346d51e03ce1536fd560c04705` (tree `e8dadc691a39aa79cd01de994584a228b629aa0d`), the head of [v1.1 PR #1](https://github.com/aahanaahir22/campaign-ledger/pull/1). The default branch was `main` at `b98aa97cca23ae0268a8a40cac0d01f140738bb0`, and the repository had no published GitHub Releases at inspection. The validation changes are on a follow-up branch based on the v1.1 PR. The fixed starting revision is the rollback point. Review the follow-up PR's head for the final commit ID.

## Environment and commands

The run used Linux 6.18.64 x86_64 with glibc 2.41, an AMD EPYC 7763 with 9 CPUs in the process affinity mask, and ext4. It used GCC 14.2.0, CMake 4.5.1, Python 3.12.16, DuckDB 2.0.1, and nlohmann-json 3.12.0. HTTP tests launched disposable child processes bound to loopback on dynamically assigned ports. Each focused track used a separate temporary store and wrote its fixture inputs, service logs, and a JSON comparison to a separate output directory.

From the repository root, with CMake 4.5.1 and a C++20 compiler available:

```bash
python3 -m venv /tmp/campaign-ledger-validation-venv
source /tmp/campaign-ledger-validation-venv/bin/activate
python -m pip install -r requirements.txt
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE="$(command -v python)"
cmake --build build --parallel 2
ctest --test-dir build --output-on-failure

evidence="$(mktemp -d)"
python scripts/http_demo.py build/campaign-ledger-http --output "$evidence/baseline-crash"
python scripts/release_validation.py ingestion build --output "$evidence/track-a"
python scripts/release_validation.py recovery build --output "$evidence/track-b"
python scripts/sustained.py build/campaign-ledger-http "$evidence/sustained" \
  --seconds 30 --revision "$(git rev-parse HEAD)" \
  --build-description "Release; GCC 14.2.0; CMake 4.5.1"
```

Run the build, suite, and HTTP demo from the starting revision to reproduce the baseline. Run the complete block from the follow-up PR head. The recorded shell installed the same pinned Python packages in an isolated target directory and set `PYTHONPATH`. The build and checks otherwise used the commands above. All five CTest cases passed at baseline and on the follow-up files. The standalone HTTP demo matched all 21 DuckDB windows after five injected process kills in both runs. The Release suite skipped zero tests. Docker was unavailable locally. The sanitizer and Docker jobs in the existing workflow belong to the GitHub CI configuration and were outside this local rerun.

## Ingestion and queries

The focused fixture exercises exact replay, an in-batch payload conflict, malformed JSON, an invalid event type followed by a valid event with the same ID, and events at −1, 0, 59,999, 60,000, and 120,000 ms. The [API contract](API.md) specifies first valid event per ID. The [reference](../scripts/reference.py) validates raw rows, keeps the earliest valid row per ID, and selects rows within each half-open interval in DuckDB.

| Batch | Accepted | Duplicate | Conflicting | Invalid |
| --- | ---: | ---: | ---: | ---: |
| Initial | 2 | 0 | 0 | 0 |
| Mixed | 4 | 1 | 1 | 2 |
| Exact replay of mixed batch | 0 | 5 | 1 | 2 |

Every receipt count matched on CLI and HTTP. All five HTTP reads while the mixed write was held before WAL sync matched the previous committed view. After release of the hold and replay, all five final windows matched DuckDB on each interface. Counts are listed as impressions, clicks, conversions, and CTR.

| Campaign and UTC millisecond window | Expected and observed during write, HTTP | Expected and observed after replay, HTTP and CLI |
| --- | --- | --- |
| launch [−60,000, 0) | 0 / 1 / 0 / null | 0 / 1 / 0 / null |
| launch [0, 60,000) | 1 / 0 / 0 / 0 | 2 / 1 / 0 / 0.5 |
| launch [60,000, 120,000) | 0 / 0 / 0 / null | 0 / 0 / 1 / null |
| launch [−60,000, 120,000) | 1 / 1 / 0 / 1 | 2 / 2 / 1 / 1 |
| missing [0, 60,000) | 0 / 0 / 0 / null | 0 / 0 / 0 / null |

## Crash recovery and replay

Three trials used WAL-only storage. Three wrote a checkpoint after the first receipt and appended a second acknowledged batch to the WAL. In both modes, the first two batches received HTTP 200 with two and one accepted events. A third batch contained two new events. The harness paused it before sync, verified that readers saw only the acknowledged batches, then released the hold. The existing fault hook killed the process after WAL sync and before the response. The client received no receipt in all six trials.

On restart, all 30 window and trial combinations matched DuckDB before retry and again afterward. The full launch window returned 1 impression, 2 clicks, 2 conversions, and CTR 2.0 in every trial. Each retry returned 0 accepted, 2 duplicates, 0 conflicts, and 0 invalid. The post-sync result is specific to the injected failure point. The standalone demo separately exercises a pre-sync process kill and checkpoint publication interruptions. These checks cover process failure on Linux. They do not simulate power loss.

The focused harness measures startup to the first successful readiness response from just before launching the child. It compares recovered counts and retries after that measurement and records them separately.

## Paced workload

The existing generator ran six five-second phases at 5 write requests per second with 200 records per request, and 20 reads per second. It used seed 1047, 8 campaigns, a 14,400-minute event range, six checkpoints, and a midpoint restart. On the starting revision the run offered 30,000 records, accepted 26,699, and reported 3,301 duplicates. All 150 writes and 600 reads returned HTTP 200. Accepted throughput was 890 events per paced second. After restart, 80 of 80 holdout windows matched DuckDB.

| Request | p50 | p95 | p99 |
| --- | ---: | ---: | ---: |
| Write | 5.26 ms | 9.58 ms | 19.55 ms |
| Read | 0.97 ms | 2.89 ms | 13.88 ms |

The capacity check used a separate 16,000-byte WAL cap. The excess batch returned 507 and preserved WAL size and committed counts. The 30-second run measured this paced workload. See [the existing v1.1 report](V1_1_VERIFICATION.md) for the longer comparison with v1.0.

## Findings and review

Zero confirmed defects and zero release blockers in the scenarios above. The two added files record and reproduce the validation. The [public replay](https://campaign-ledger-sepia.vercel.app/) returned HTTP 200 during validation.

Both tracks were automated. If peers independently reproduce one of the tracks, they can attach their `results.json` and record their Git revision and observation here or in the follow-up PR.

| Reviewer | Command after building and creating an evidence directory | Expected result | Status and observation |
| --- | --- | --- | --- |
| Peer 1 | `python scripts/release_validation.py ingestion build --output "$evidence/peer-1"` | Five final query windows match on HTTP and CLI. Held reads see the prior state. | Pending |
| Peer 2 | `python scripts/release_validation.py recovery build --output "$evidence/peer-2"` | Three WAL-only and three checkpoint-plus-WAL trials pass. Thirty recovered window comparisons match. Each retry accepts zero new events. | Pending |
