"""Record an isolated HTTP crash and verify the same query before/after retry."""

import argparse
import hashlib
import json
import signal
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from http_client import Server, query
from http_demo import record_crash
from reference import calculate
from workload import write_ndjson


def capture(binary, root, output, revision):
    campaign = "winter-launch"
    window = [campaign, 0, 60000]
    events = [
        {"event_id": name, "campaign_id": campaign, "event_type": kind, "event_time_ms": time}
        for name, kind, time in [
            ("showcase-1", "impression", 1000), ("showcase-2", "impression", 2000),
            ("showcase-3", "click", 3000), ("showcase-4", "conversion", 4000),
        ]
    ]
    first, uncertain = root / "initial.ndjson", root / "retry.ndjson"
    write_ndjson(first, events[:1])
    write_ndjson(uncertain, events[1:])
    canonical = first.read_bytes() + uncertain.read_bytes()
    db = root / "data"

    def counts(server):
        status, result = query(server.port, *window)
        assert status == 200, result
        return result

    initial_log, crash_log, recovery_log = (root / name for name in ("initial.log", "crash.log", "recovery.log"))
    with Server(binary, db, initial_log) as server:
        status, receipt = server.ingest(first.read_bytes())
        assert status == 200 and receipt["accepted"] == 1, receipt
        before = counts(server)
        assert before == calculate([first], [window], root)[0]

    with Server(binary, db, crash_log, fault="after-log-sync") as server:
        crash = record_crash(server, "after-log-sync", lambda: server.ingest(uncertain.read_bytes()))
        assert crash["exit_code"] == -signal.SIGKILL

    with Server(binary, db, recovery_log) as server:
        recovered = counts(server)
        status, retry = server.ingest(uncertain.read_bytes())
        after = counts(server)
    reference = calculate([first, uncertain], [window], root)[0]
    assert status == 200 and retry["accepted"] == 0 and retry["duplicate"] == 3, retry
    assert recovered == after == reference, (recovered, after, reference)

    # Keep only the local engine's event names/counters. Listener addresses,
    # host paths and configuration aren't needed for the public evidence.
    logs = {}
    for log in (initial_log, crash_log, recovery_log):
        logs[log.name] = [json.loads(line) for line in log.read_text().splitlines()
                          if json.loads(line).get("event") in {"recovered", "request", "checkpoint"}]
    output.mkdir(parents=True, exist_ok=True)
    (output / "scenario.ndjson").write_bytes(canonical)
    (output / "capture.json").write_text(json.dumps({
        "schema": 1,
        "mode": "recorded_http",
        "revision": revision,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "window": window,
        "initial_receipt": receipt,
        "before": before,
        "crash": crash,
        "recovered": recovered,
        "retry": retry,
        "after": after,
        "duckdb": reference,
        "logs": logs,
    }, indent=2) + "\n")
    names = ("capture.json", "scenario.ndjson", "extended-v1.json")
    manifest = {name: hashlib.sha256((output / name).read_bytes()).hexdigest()
                for name in names if (output / name).exists()}
    (output / "SHA256SUMS").write_text("".join(f"{digest}  {name}\n" for name, digest in manifest.items()))
    print("SHOWCASE PASS: real process kill; 3 duplicate retries; unchanged counts match DuckDB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        capture(args.binary.resolve(), Path(tmp), args.output, args.revision)
