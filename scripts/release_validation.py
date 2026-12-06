"""Verify Campaign Ledger v1.1 through its CLI and local HTTP interface."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile
import time

from http_client import Server, await_condition, query
from http_demo import record_crash
from reference import calculate


WINDOWS = [
    ["launch", -60_000, 0],
    ["launch", 0, 60_000],
    ["launch", 60_000, 120_000],
    ["launch", -60_000, 120_000],
    ["missing", 0, 60_000],
]


def event(event_id, kind, timestamp):
    return json.dumps(dict(event_id=event_id, campaign_id="launch",
                           event_type=kind, event_time_ms=timestamp))


def fixture(root, name, rows):
    path = root / f"{name}.ndjson"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def assert_equal(observed, expected):
    if observed != expected:
        raise AssertionError(f"expected {expected!r}, observed {observed!r}")


def receipt(result, accepted, duplicate=0, conflicting=0, invalid=0):
    expected = dict(accepted=accepted, duplicate=duplicate, conflicting=conflicting, invalid=invalid)
    assert_equal({key: result[key] for key in expected}, expected)
    return expected


def post(server, fixture_path, accepted, duplicate=0, conflicting=0, invalid=0):
    status, result = server.ingest(fixture_path.read_bytes())
    assert_equal((status, result["outcome"]), (200, "committed"))
    receipt(result, accepted, duplicate, conflicting, invalid)
    return result


def expected_windows(root, *paths):
    return calculate(paths, WINDOWS, root)


def check_http(server, expected):
    actual = [query(server.port, *window) for window in WINDOWS]
    assert_equal(actual, [(200, row) for row in expected])
    return [row for _, row in actual]


def cli(binary, data, *args):
    output = subprocess.check_output([binary, "--dir", data, *args], text=True,
                                     stderr=subprocess.PIPE)
    return [json.loads(line) for line in output.splitlines()]


def ingestion(root, cli_binary, http_binary):
    baseline = fixture(root, "acknowledged", [event("negative", "click", -1),
                                               event("start", "impression", 0)])
    mixed = fixture(root, "mixed", [
        event("boundary-left", "click", 59_999),
        event("boundary", "conversion", 60_000),
        event("exclusive-end", "impression", 120_000),
        event("start", "impression", 0),
        event("boundary", "click", 60_000),
        event("first-valid", "unknown", 1),
        event("first-valid", "impression", 1),
        "{",
    ])
    window_file = fixture(root, "queries", [json.dumps(window) for window in WINDOWS])
    before = expected_windows(root, baseline)
    after = expected_windows(root, baseline, mixed, mixed)

    cli_data = root / "cli-store"
    cli_receipts = []
    for path, counts in [(baseline, (2,)), (mixed, (4, 1, 1, 2)), (mixed, (0, 5, 1, 2))]:
        cli_receipts.append(receipt(cli(cli_binary, cli_data, "ingest", path)[0], *counts))
    cli_windows = cli(cli_binary, cli_data, "query-many", window_file)
    assert_equal(cli_windows, after)

    http_data = root / "http-store"
    with Server(http_binary, http_data, root / "initial.log") as server:
        first = post(server, baseline, 2)
    gate = root / "sync-gate"
    with Server(http_binary, http_data, root / "concurrent.log",
                hold=("before-sync", gate)) as server, ThreadPoolExecutor(1) as pool:
        future = pool.submit(post, server, mixed, 4, 1, 1, 2)
        try:
            await_condition(lambda: gate.with_suffix(".entered").exists())
            assert_equal(future.done(), False)
            during = check_http(server, before)
        finally:
            gate.with_suffix(".release").touch()
        second = future.result()
        assert_equal([record["status"] for record in second["records"]],
                     ["accepted", "accepted", "accepted", "duplicate", "conflicting",
                      "invalid", "accepted", "invalid"])
        third = post(server, mixed, 0, 5, 1, 2)
        http_windows = check_http(server, after)

    return dict(windows=WINDOWS, cli_receipts=cli_receipts,
                http_receipts=[first, second, third],
                expected_during=before, observed_during=during,
                expected_final=after, observed_cli=cli_windows, observed_http=http_windows)


def recovery_trial(root, http_binary, with_checkpoint):
    prefix = fixture(root, "acknowledged-prefix", [event("prefix", "click", -1),
                                                    event("start", "impression", 0)])
    tail = fixture(root, "acknowledged-tail", [event("tail", "conversion", 60_000)])
    inflight = fixture(root, "unacknowledged", [event("new", "click", 59_999),
                                                event("newer", "conversion", 60_000)])
    acknowledged = expected_windows(root, prefix, tail)
    complete = expected_windows(root, prefix, tail, inflight, inflight)
    data = root / "store"
    checkpoint = data / "checkpoint.bin"
    gate = root / "sync-gate"
    with Server(http_binary, data, root / "initial.log") as server:
        prefix_receipt = post(server, prefix, 2)
        if with_checkpoint:
            server.checkpoint()
            await_condition(lambda: server.metrics()["campaign_ledger_checkpoints_total"] == 1)
        assert_equal(checkpoint.is_file(), with_checkpoint)
        tail_receipt = post(server, tail, 1)

    with Server(http_binary, data, root / "interrupted.log", fault="after-log-sync",
                hold=("before-sync", gate)) as server, ThreadPoolExecutor(1) as pool:
        future = pool.submit(server.ingest, inflight.read_bytes())
        try:
            await_condition(lambda: gate.with_suffix(".entered").exists())
            assert_equal(future.done(), False)
            observed_acknowledged = check_http(server, acknowledged)
        finally:
            gate.with_suffix(".release").touch()
        crash = record_crash(server, "after-log-sync", future.result)

    with Server(http_binary, data, root / "restarted.log") as server:
        assert_equal(server.call("GET", "/health/ready")[0], 200)
        ready_ms = (time.monotonic_ns() - server.started) / 1_000_000
        before_retry = check_http(server, complete)
        retry = post(server, inflight, 0, 2)
        after_retry = check_http(server, complete)

    return dict(checkpoint=with_checkpoint, windows=WINDOWS,
                acknowledged=[prefix_receipt, tail_receipt],
                expected_during=acknowledged, observed_during=observed_acknowledged,
                interrupted=crash, startup_to_ready_ms=ready_ms,
                expected_recovered=complete, observed_before_retry=before_retry,
                retry=retry, observed_after_retry=after_retry)


def recover(root, http_binary):
    trials = []
    for mode, checkpoint in [("wal-only", False), ("checkpoint-plus-wal", True)]:
        for trial in range(1, 4):
            trial_root = root / f"{mode}-{trial}"
            trial_root.mkdir()
            trials.append(dict(mode=mode, trial=trial,
                               **recovery_trial(trial_root, http_binary, checkpoint)))
    return trials


def retain_evidence(root, output):
    for path in sorted(root.rglob("*")):
        if path.suffix in {".ndjson", ".log"} and path.name != "oracle-validated.ndjson":
            destination = output / "inputs-and-logs" / path.relative_to(root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("track", choices=["ingestion", "recovery"])
    parser.add_argument("build", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="New directory for fixtures and results")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    build = args.build.resolve()
    http_binary = build / "campaign-ledger-http"
    with tempfile.TemporaryDirectory(prefix="store-", dir=args.output) as temporary:
        root = Path(temporary)
        try:
            if args.track == "ingestion":
                result = ingestion(root, build / "campaign-ledger", http_binary)
                label = (f"{len(WINDOWS)} windows matched DuckDB on HTTP and CLI; "
                         "held reads matched committed state")
            else:
                result = recover(root, http_binary)
                label = (f"{len(result)} successful process kills; "
                         f"{len(result) * len(WINDOWS)} recovered windows matched DuckDB")
        finally:
            retain_evidence(root, args.output)
    (args.output / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"PASS: {label}")


if __name__ == "__main__":
    main()
