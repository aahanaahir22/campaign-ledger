# Campaign Ledger crash showcase

[Replay a real crash](https://campaign-ledger-replay.vercel.app/). The site serves a synthetic fixture and recorded HTTP evidence.

1. The starter request records one impression and receives a committed receipt.
2. The next request submits three events. The harness stops the server with SIGKILL after the WAL sync and before the response.
3. The restarted service reports two impressions, one click and one conversion for the selected UTC minute.
4. A retry of the same three event IDs produces three duplicates and no additions. A second query returns the same counts.
5. DuckDB independently computes the expected answer from the synthetic input.

The capture tests a process kill on a single Linux node. See [storage assumptions](STORAGE.md) for the durability model. See the [extended run](../showcase/evidence/extended-v1.json) for five distinct process kills and 21 comparison windows.

## Reproduce the capture

Build and install the requirements using the [quickstart](../README.md#build-and-review-in-five-minutes), then run:

```sh
python scripts/showcase_capture.py build/campaign-ledger-http \
  --output /tmp/campaign-ledger-evidence \
  --revision "$(git rev-parse HEAD)"
(cd /tmp/campaign-ledger-evidence && sha256sum -c SHA256SUMS)
python -m http.server 8017 --bind 127.0.0.1 --directory showcase
```

The script uses real loopback HTTP requests to throwaway server processes. The static replay uses the checked-in capture. To replay the fresh local fixture, copy its `capture.json` and `scenario.ndjson` into a scratch copy of the showcase.

## Baseline rerun

Pinned engine commit `b98aa97cca23ae0268a8a40cac0d01f140738bb0`. Linux x86-64, GCC 14.2.0, CMake Release, pinned DuckDB 2.0.1. All five CTest groups passed. A three-trial rerun of the existing HTTP benchmark measured median normal-load query p95 of 6.90 ms serialized and 3.01 ms concurrent. The published v1 runs in [HTTP benchmarks](HTTP_BENCHMARKS.md) used a different machine. The focused showcase displays correctness evidence from this rerun's engine revision.
