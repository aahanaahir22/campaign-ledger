"""Measure v2 storage, memory, restart, and offline restore on fixed synthetic input."""

import argparse
import json
import tempfile
import time
from pathlib import Path

from http_client import Server, query
from store_tools import identity, transfer


def measure(http, cli, root, limit):
    data = root / "store"
    samples = []
    config = ("--disk-index", "--wal-max-bytes", "1048576")
    with Server(http, data, root / "capacity.log", *config) as server:
        begin = time.monotonic()
        for batch in range(1, limit + 1):
            records = [{"event_id": f"{batch:06d}-{i:04d}-" + "e" * 220,
                        "campaign_id": "capacity", "event_time_ms": (batch % 24) * 60000,
                        "event_type": "impression"} for i in range(1000)]
            payload = b"".join((json.dumps(row) + "\n").encode() for row in records)
            status, receipt = server.ingest(payload)
            assert status == 200 and receipt["accepted"] == 1000, receipt
            if batch % 20 == 0 or batch == limit:
                metrics = server.metrics()
                samples.append({"events": batch * 1000,
                                "elapsed_s": round(time.monotonic() - begin, 3),
                                "read_pulse": query(server.port, "capacity", 0, 24 * 60000)[0],
                                "index_bytes": (data / "index.v2.sqlite").stat().st_size,
                                "active_wal_bytes": metrics["campaign_ledger_wal_bytes"],
                                "reclaimed_bytes": metrics["campaign_ledger_wal_reclaimed_bytes_total"],
                                "peak_rss_kib": metrics["campaign_ledger_peak_rss_kib"]})
    begin = time.monotonic()
    with Server(http, data, root / "restart.log") as server:
        readiness = server.call("GET", "/health/ready")
        restart_ms = (time.monotonic() - begin) * 1000
        assert readiness[0] == 200
        assert query(server.port, "capacity", 0, 24 * 60000)[1]["impressions"] == limit * 1000
    backup, restored = root / "backup", root / "restored"
    start = time.monotonic()
    transfer("backup", cli, data, backup)
    backup_ms = (time.monotonic() - start) * 1000
    start = time.monotonic()
    transfer("restore", cli, backup, restored)
    with Server(http, restored, root / "restored.log") as server:
        assert server.call("GET", "/health/ready")[0] == 200
        assert query(server.port, "capacity", 0, 24 * 60000)[1]["impressions"] == limit * 1000
        restore_ms = (time.monotonic() - start) * 1000
    assert identity(cli, restored) == identity(cli, data)
    return {"samples": samples, "restart_ready_ms": round(restart_ms, 3),
            "backup_ms": round(backup_ms, 3), "restore_ready_ms": round(restore_ms, 3),
            "verified_count": limit * 1000, "cache_target_kib": 8192,
            "wal_segment_budget_bytes": 1048576}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("http", type=Path)
    parser.add_argument("cli", type=Path)
    parser.add_argument("--batches", type=int, default=160)
    args = parser.parse_args()
    if args.batches < 1:
        parser.error("batches must be positive")
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(measure(args.http.resolve(), args.cli.resolve(), Path(directory), args.batches), indent=2))
