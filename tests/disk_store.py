"""Process recovery, generation retirement, and offline migration on v2."""

from concurrent.futures import ThreadPoolExecutor
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from http_client import Server, query
from http_demo import record_crash
from reference import calculate
from store_tools import identity, run, transfer


def body(event_id, kind="impression", ts=0):
    return (json.dumps({"event_id": event_id, "event_type": kind,
                        "campaign_id": "test", "event_time_ms": ts}) + "\n").encode()


def test_crash(http, root, stage):
    data = root / stage
    warmup = body("acknowledged")
    pending = body("late", "conversion", -1) + body("second", "click")
    with Server(http, data, root / "before.log", "--disk-index") as server:
        status, result = server.ingest(warmup)
        assert status == 200 and result["accepted"] == 1
    with Server(http, data, root / "during.log", fault=stage) as server:
        if stage.startswith("segment-"):
            record_crash(server, "checkpoint-" + stage, server.checkpoint)
            pending = warmup
        else:
            record_crash(server, stage, lambda: server.ingest(pending))
    with Server(http, data, root / "after.log") as server:
        status, result = server.ingest(pending)
        assert status == 200 and result["accepted"] + result["duplicate"] == pending.count(b"\n"), result
        if stage != "before-log-sync":
            assert result["accepted"] == 0, result
        status, conflict = server.ingest(body("acknowledged", "click"))
        assert status == 200 and conflict["conflicting"] == 1
        fixture = root / "fixture.ndjson"
        fixture.write_bytes(warmup + pending)
        windows = [["test", -60000, 60000], ["test", 0, 60000], ["missing", -60000, 0]]
        expected = calculate([fixture], windows, root)
        assert [query(server.port, *window) for window in windows] == [(200, row) for row in expected]
    assert len(list(data.glob("events-v2-*.wal"))) <= 2


def test_retirement(http, cli, root):
    data = root / "rollover"
    with Server(http, data, root / "rollover.log", "--disk-index", "--wal-max-bytes", "1024") as server:
        for i in range(4):
            payload = b"".join(body(f"roll-{i}-{j}") for j in range(16))
            status, receipt = server.ingest(payload)
            assert status == 200 and receipt["accepted"] == 16, receipt
        assert server.metrics()["campaign_ledger_wal_reclaimed_bytes_total"] > 1024
        status, receipt = server.ingest(b"".join(body(f"wide-{i}") for i in range(40)))
        assert status == 507 and receipt["outcome"] == "rejected", receipt
        assert query(server.port, "test", 0, 60000)[1]["impressions"] == 64
        assert server.call("GET", "/health/read")[0] == 200
        assert len(list(data.glob("events-v2-*.wal"))) == 1
    with Server(http, data, root / "reserve.log", "--disk-reserve-bytes", str(2**64 - 1)) as server:
        status, receipt = server.ingest(body("cannot-fit"))
        assert status == 507 and receipt == {"error": "volume reserve would be exceeded", "outcome": "rejected"}
        assert query(server.port, "test", 0, 60000)[1]["impressions"] == 64
    assert json.loads(run(cli, data, "stats"))["unique_events"] == 64
    backup = root / "backup"
    restored = root / "restored"
    transfer("backup", cli, data, backup)
    transfer("restore", cli, backup, restored)
    assert identity(cli, data) == identity(cli, restored)
    with Server(http, restored, root / "restored.log") as server:
        status, result = server.ingest(body("roll-0-0"))
        assert status == 200 and result["duplicate"] == 1
    (backup / "manifest.json").write_text("{}")
    try:
        transfer("restore", cli, backup, root / "invalid-restore")
    except ValueError:
        assert not (root / "invalid-restore").exists()
    else:
        raise AssertionError("restored a misdeclared backup")


def test_concurrency_and_corruption(http, cli, root):
    data = root / "concurrent"
    with Server(http, data, root / "concurrent.log", "--disk-index") as server:
        with ThreadPoolExecutor(max_workers=4) as writers:
            rows = list(writers.map(server.ingest, [body("same")] * 4))
        assert all(status == 200 for status, _ in rows)
        assert sum(row["accepted"] for _, row in rows) == 1
        assert sum(row["duplicate"] for _, row in rows) == 3
    wal = next(data.glob("events-v2-*.wal"))
    with wal.open("ab") as output:
        output.write(b"\x01\x02")
    results = json.loads(run(cli, data, "stats"))
    assert results["unique_events"] == 1 and results["tail_bytes_removed"] == 2
    with wal.open("ab") as output:
        output.write(b"invalid header")
    result = subprocess.run([cli, "--dir", data, "stats"], capture_output=True, text=True, timeout=10)
    assert result.returncode != 0 and "invalid WAL frame header" in result.stderr


def test_migrate(cli, root):
    old = root / "legacy"
    fixture = Path(__file__).parent / "fixtures" / "prior-store"
    shutil.copytree(fixture, old)
    source_hashes = {p.name: p.read_bytes() for p in old.iterdir()}
    migrated = root / "migrated"
    result = transfer("migrate", cli, old, migrated)
    assert result["events"] > 0
    assert {p.name: p.read_bytes() for p in old.iterdir()} == source_hashes
    assert identity(cli, old) == identity(cli, migrated)
    bad = root / "corrupt"
    shutil.copytree(migrated, bad)
    (next(bad.glob("events-v2-*.wal"))).unlink()
    status = subprocess.run([cli, "--dir", bad, "stats"], capture_output=True, text=True, timeout=10)
    assert status.returncode != 0 and "open v2 WAL" in status.stderr


if __name__ == "__main__":
    http, cli = (Path(arg).resolve() for arg in sys.argv[1:])
    with TemporaryDirectory() as temp:
        root = Path(temp)
        for stage in ("before-log-sync", "after-log-sync", "before-index-commit", "after-index-commit",
                      "segment-before-directory-sync", "segment-after-directory-sync",
                      "segment-before-index-switch", "segment-after-index-switch", "segment-after-unlink"):
            test_crash(http, root, stage)
        test_retirement(http, cli, root)
        test_migrate(cli, root)
        test_concurrency_and_corruption(http, cli, root)
    print("disk store: nine process kills, DuckDB counts, WAL reclamation, migration, and restore passed")
