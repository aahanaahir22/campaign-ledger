"""Verify v2 recovery with controlled process kills and an isolated full filesystem."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from http_client import Server, await_condition, query
from http_demo import record_crash
from reference import calculate

WINDOWS = [["pressure", 0, 60000], ["pressure", 60000, 120000], ["pressure", 0, 120000]]


def events(start, count, kind="impression"):
    return b"".join((json.dumps({"event_id": f"pressure-{i:09d}-" + "x" * 180,
                                "campaign_id": "pressure", "event_type": kind,
                                "event_time_ms": (i % 2) * 60000}) + "\n").encode()
                    for i in range(start, start + count))


def oracle(root, expected, port):
    file = root / "oracle.ndjson"
    file.write_bytes(expected)
    counts = calculate([file], WINDOWS, root)
    actual = [query(port, *window) for window in WINDOWS]
    assert actual == [(200, result) for result in counts], actual
    return [{"window": window, "engine": response[1], "duckdb": result}
            for window, response, result in zip(WINDOWS, actual, counts, strict=True)]


def compact(receipt):
    return {key: value for key, value in receipt.items() if key != "records"}


def startup(log):
    return next(row for line in log.read_text().splitlines()
                if (row := json.loads(line)).get("event") == "recovered")


def expected_digest(body):
    digest = hashlib.sha256()
    for line in body.splitlines():
        row = json.dumps(json.loads(line), sort_keys=True, separators=(",", ":"))
        digest.update(row.encode() + b"\n")
    return digest.hexdigest()


def export_digest(cli, store):
    with tempfile.TemporaryFile() as output:
        subprocess.run([cli, "--dir", store, "export"], stdout=output, check=True, timeout=60)
        output.seek(0)
        return hashlib.file_digest(output, "sha256").hexdigest()


def cold(http, cli, root, trials):
    seed = root / "seed"
    config = ("--disk-index", "--wal-max-bytes", "400000")
    acknowledged = events(0, 50000)
    with Server(http, seed, root / "seed.log", *config) as server:
        for index in range(0, 50000, 1000):
            status, receipt = server.ingest(events(index, 1000))
            assert status == 200 and receipt["accepted"] == 1000
        metrics = server.metrics()
    assert metrics["campaign_ledger_index_bytes"] > 8 * 1024 * 1024
    assert metrics["campaign_ledger_checkpoints_total"] > 1
    results = []
    for count in (0, 25, 950):
        case = root / f"tail-{count}"
        shutil.copytree(seed, case)
        tail = events(50000, count)
        if count:
            with Server(http, case, root / "failure.log", fault="after-log-sync") as server:
                record_crash(server, "after-log-sync", lambda: server.ingest(tail))
        canonical_digest = expected_digest(acknowledged + tail)
        for trial in range(trials):
            for mode in (("warm", "file-evicted") if trial % 2 == 0 else ("file-evicted", "warm")):
                launch = root / "launch"
                shutil.copytree(case, launch)
                for file in launch.iterdir():
                    if not file.is_file():
                        continue
                    with file.open("rb") as stream:
                        if mode == "warm":
                            while stream.read(1 << 20):
                                pass
                        else:
                            os.fsync(stream.fileno())
                            os.posix_fadvise(stream.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                log = root / "restart.log"
                started = time.monotonic_ns()
                with Server(http, launch, log) as server:
                    assert server.call("GET", "/health/ready")[0] == 200
                    ready_us = (time.monotonic_ns() - started) // 1000
                    status, first = query(server.port, *WINDOWS[-1])
                    first_query_us = (time.monotonic_ns() - started) // 1000
                    assert status == 200 and first["impressions"] == 50000 + count
                    checks = oracle(root, acknowledged + tail, server.port)
                    for payload in [events(0, 1), events(49999, 1), tail]:
                        if payload:
                            status, receipt = server.ingest(payload)
                            assert status == 200 and receipt["duplicate"] == payload.count(b"\n")
                assert export_digest(cli, launch) == canonical_digest
                recovered = startup(log)
                assert recovered["replayed"] == count, recovered
                results.append({"mode": mode, "trial": trial + 1, "ready_us": ready_us,
                                "first_query_us": first_query_us, "tail_frames": count,
                                "tail_bytes": count * (25 + len("pressure") + len("pressure-000000000-") + 180),
                                "recovery_us": recovered["recovery_us"], "canonical_events_sha256": canonical_digest,
                                "verified_event_ids": 50000 + count, "checks": checks})
                shutil.rmtree(launch)
    return {"cache_method": "warm: read every store file; file-evicted: fsync + POSIX_FADV_DONTNEED on each copied store file; advisory, no host-wide cache flush",
            "seed_records": 50000, "index_bytes": metrics["campaign_ledger_index_bytes"],
            "rollovers": metrics["campaign_ledger_checkpoints_total"], "trials": results}


def space(path):
    stat = os.statvfs(path)
    return {"total": stat.f_blocks * stat.f_frsize, "available": stat.f_bavail * stat.f_frsize}


def full(http, root, volume):
    if not os.path.ismount(volume) or space(volume)["total"] > 128 << 20 or any(volume.iterdir()):
        raise ValueError("use a disposable mounted filesystem of at most 128 MiB")
    data = volume / "data"
    initial, pending, rejected = events(0, 10), events(10, 95), events(1000, 1)
    with Server(http, data, root / "seed.log", "--disk-index", "--disk-reserve-bytes", "0") as server:
        status, receipt = server.ingest(initial)
        assert status == 200 and receipt["accepted"] == 10
    with Server(http, data, root / "reserve.log", "--disk-reserve-bytes", str(space(volume)["total"])) as server:
        reserve_status, reserve_outcome = server.ingest(rejected)
        assert reserve_status == 507 and reserve_outcome["outcome"] == "rejected"
        readable = query(server.port, *WINDOWS[-1])
        assert readable[0] == 200 and readable[1]["impressions"] == 10
    filler = volume / "space-filler"
    marker = root / "hold"
    failure_log = root / "failure.log"
    with Server(http, data, failure_log, "--disk-reserve-bytes", "0",
                hold=("before-append", marker)) as server:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            request = executor.submit(server.ingest, pending)
            await_condition(lambda: Path(str(marker) + ".entered").exists())
            before = space(volume)
            try:
                with filler.open("xb") as output:
                    os.posix_fallocate(output.fileno(), 0, before["available"])
                full_space = space(volume)
                assert full_space["available"] == 0, full_space
            finally:
                Path(str(marker) + ".release").touch()
            status, outcome = request.result(timeout=10)
        assert status == 503 and outcome["outcome"] == "uncertain", outcome
        ready = server.call("GET", "/health/ready")[0]
        reads = query(server.port, *WINDOWS[-1])[0]
        assert ready == reads == 503
    failure = [item for line in failure_log.read_text().splitlines()
               if (item := json.loads(line)).get("event") == "storage_failure"]
    assert failure and "No space left on device" in failure[-1]["error"], failure
    filler.unlink()
    restored = space(volume)
    with Server(http, data, root / "restart.log", "--disk-reserve-bytes", "0") as server:
        status, seed_retry = server.ingest(initial)
        assert status == 200 and seed_retry["duplicate"] == 10
        status, receipt = server.ingest(pending)
        assert status == 200 and receipt["accepted"] + receipt["duplicate"] == 95
        status, replay = server.ingest(pending)
        assert status == 200 and replay["duplicate"] == 95
        status, conflict = server.ingest(events(10, 1, "click"))
        assert status == 200 and conflict["conflicting"] == 1
        status, absent = server.ingest(rejected)
        assert status == 200 and absent["accepted"] == 1
        checks = oracle(root, initial + pending + rejected, server.port)
    return {"reserve": {"http": reserve_status, "response": reserve_outcome, "read": readable},
            "filesystem": {"before": before, "full": full_space, "restored": restored},
            "enospc": {"http": 503, "response": outcome, "ready_http": ready, "read_http": reads, "log": failure},
            "retry": compact(receipt), "repeat": compact(replay), "conflict": compact(conflict),
            "reserve_event_first_accepted_after_recovery": compact(absent),
            "restart": startup(root / "restart.log"), "checks": checks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("http", type=Path)
    parser.add_argument("--cli", type=Path, help="CLI executable, defaults to the HTTP binary’s sibling")
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--full-volume", type=Path, help="empty disposable bounded tmpfs mount")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        http = args.http.resolve()
        cli = args.cli.resolve() if args.cli else http.with_name("campaign-ledger")
        output = full(http, root, args.full_volume) if args.full_volume else cold(http, cli, root, args.trials)
        print(json.dumps(output, indent=2))
