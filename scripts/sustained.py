"""Measure a paced, deterministic HTTP workload through checkpoints and restart."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import time

from http_benchmark import histogram
from http_client import Server, await_condition, query
from reference import calculate
from workload import generate, queries

SEED = 1047
CAMPAIGNS = 8
MINUTES = 14_400
BATCH = 200
WRITERS = 3
READERS = 5
THREADS = 16
PENDING = 4
CHECKPOINTS = 6
WRITE_RATE = 5
READ_RATE = 20


def paced(rate, start, count, offset, send):
    remaining = start + (count + offset) / rate - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)
    before = time.perf_counter_ns()
    status, response = send(count)
    return status, response, time.perf_counter_ns() - before


def write_request(server, index, batches, start):
    status, body, elapsed = paced(WRITE_RATE, start, index, 0,
                                  lambda i: server.ingest(batches[i]))
    return {"index": index, "status": status, "ns": elapsed,
            "accepted": body.get("accepted", 0), "duplicate": body.get("duplicate", 0)}


def read_request(server, index, windows, start):
    status, _, elapsed = paced(READ_RATE, start, index, 0.5,
                               lambda i: query(server.port, *windows[i]))
    return {"index": index, "status": status, "ns": elapsed}


def file_bytes(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def sample(server, data, start):
    metrics = server.metrics()
    memory = dict(line.split(":", 1) for line in
                  Path(f"/proc/{server.child.pid}/status").read_text().splitlines() if ":" in line)
    return {"seconds": round(time.monotonic() - start, 3),
            "rss_kib": int(memory["VmRSS"].split()[0]),
            "peak_rss_kib": metrics["campaign_ledger_peak_rss_kib"],
            "wal_bytes": file_bytes(data / "events.wal"),
            "checkpoint_bytes": file_bytes(data / "checkpoint.bin"),
            "temporary_checkpoint_bytes": file_bytes(data / "checkpoint.tmp"),
            "checkpoints": metrics["campaign_ledger_checkpoints_total"]}


def checkpoint_records(log):
    return [event for line in log.read_text().splitlines()
            if (event := json.loads(line)).get("event") == "checkpoint"]


def phase(server, data, start, duration, batches, windows):
    samples = []
    checks_before = server.metrics()["campaign_ledger_checkpoints_total"]
    next_sample = start
    checkpoint_at = start + duration / 2
    checkpoint_sent = False
    with ThreadPoolExecutor(WRITERS) as writers, ThreadPoolExecutor(READERS) as readers:
        writes = [writers.submit(write_request, server, i, batches, start)
                  for i in range(len(batches))]
        reads = [readers.submit(read_request, server, i, windows, start)
                 for i in range(len(windows))]
        while time.monotonic() < start + duration:
            now = time.monotonic()
            if now >= checkpoint_at and not checkpoint_sent:
                server.checkpoint()
                checkpoint_sent = True
            if now >= next_sample:
                samples.append(sample(server, data, start))
                next_sample += min(1.0, duration / 5)
            time.sleep(min(0.02, duration / 100))
        writes = [job.result() for job in writes]
        reads = [job.result() for job in reads]
    await_condition(
        lambda: server.metrics()["campaign_ledger_checkpoints_total"] == checks_before + 1, timeout=60
    )
    samples.append(sample(server, data, start))
    return writes, reads, samples


def summarize(rows):
    return {"statuses": dict(Counter(str(row["status"]) for row in rows)),
            "successful_latency": histogram([row["ns"] for row in rows if row["status"] == 200])}


def make_batches(epoch, batches_count):
    rows = (json.dumps(dict(event, event_id=f"{epoch}-{event['event_id']}"),
                       separators=(",", ":")).encode() + b"\n"
            for event in generate(batches_count * BATCH, CAMPAIGNS, MINUTES, 0.08, 0.12, SEED + epoch))
    return [b"".join(next(rows) for _ in range(BATCH)) for _ in range(batches_count)]


def ready(server):
    status, result = server.call("GET", "/health/ready")
    if status != 200:
        raise RuntimeError(f"server did not become ready: {result}")
    return (time.monotonic_ns() - server.started) / 1e6


def require_reference(server, windows, expected):
    actual = [query(server.port, *window) for window in windows]
    if actual != [(200, answer) for answer in expected]:
        raise AssertionError("recovered windows differ from DuckDB")


def capacity_probe(binary, root):
    # Use a fresh store and a deliberately small limit to verify full-batch
    # capacity rejection. This is independent of the paced workload.
    batch = make_batches(0, 1)[0]
    with Server(binary, root / "capacity", root / "capacity.log",
                "--wal-max-bytes", "16000") as server:
        first_status, receipt = server.ingest(batch)
        prior = query(server.port, "campaign-0", 0, MINUTES * 60_000)
        before = server.metrics()["campaign_ledger_wal_bytes"]
        next_status, rejection = server.ingest(make_batches(1, 1)[0])
        after = server.metrics()["campaign_ledger_wal_bytes"]
        duplicate_status, duplicate = server.ingest(batch)
        if (first_status, next_status, duplicate_status) != (200, 507, 200):
            raise AssertionError((first_status, next_status, duplicate_status))
        if before != after or query(server.port, "campaign-0", 0, MINUTES * 60_000) != prior:
            raise AssertionError("capacity rejection changed committed state")
        if duplicate["accepted"] or duplicate["duplicate"] != BATCH:
            raise AssertionError(duplicate)
        return {"limit_bytes": 16000, "wal_bytes": after, "first_accepted": receipt["accepted"],
                "excess_status": next_status, "outcome": rejection["outcome"],
                "duplicates_acknowledged": duplicate["duplicate"]}


def run(args):
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    data = root / "store"
    truth = root / "acknowledged.ndjson"
    duration = args.seconds / CHECKPOINTS
    writes, reads, samples, checkpoints, restarts = [], [], [], [], []
    command_args = ["--threads", str(THREADS), "--pending-writes", str(PENDING)]
    started = time.monotonic()
    server = None
    previous_first = None
    try:
        with truth.open("wb") as acknowledged:
            for epoch in range(CHECKPOINTS):
                if epoch in (0, CHECKPOINTS // 2):
                    if server is not None:
                        server.stop()
                        checkpoints.extend(checkpoint_records(server.log))
                    server = Server(args.binary.resolve(), data, root / f"server-{epoch}.log", *command_args)
                    restarts.append(ready(server))
                batches = make_batches(epoch, math.floor(duration * WRITE_RATE))
                first = batches[0]
                if previous_first is not None:
                    batches[-1] = previous_first
                previous_first = first
                windows = list(queries(math.floor(duration * READ_RATE), CAMPAIGNS, MINUTES, SEED + epoch))
                epoch_started = time.monotonic()
                written, queried, observed = phase(server, data, epoch_started, duration, batches, windows)
                for row, body in zip(written, batches, strict=True):
                    if row["status"] == 200:
                        acknowledged.write(body)
                    row["epoch"] = epoch
                for row in queried:
                    row["epoch"] = epoch
                if any(row["status"] != 200 for row in written + queried):
                    raise AssertionError(f"paced workload failed in epoch {epoch}: "
                                         f"{summarize(written)}, {summarize(queried)}")
                for row in observed:
                    row.update(epoch=epoch, run_seconds=round(epoch_started - started + row["seconds"], 3))
                writes.extend(written)
                reads.extend(queried)
                samples.extend(observed)
                acknowledged.flush()
                print(f"epoch {epoch + 1}/{CHECKPOINTS}: {len(written)} writes, "
                      f"{len(queried)} reads, {observed[-1]['wal_bytes']} WAL bytes", flush=True)
    finally:
        if server is not None:
            server.stop()
            checkpoints.extend(checkpoint_records(server.log))
    holdout = list(queries(80, CAMPAIGNS, MINUTES, SEED + 99))
    expected = calculate([truth], holdout, root)
    with Server(args.binary.resolve(), data, root / "verify.log", *command_args) as recovered:
        final_ready = ready(recovered)
        require_reference(recovered, holdout, expected)
    accepted = sum(row["accepted"] for row in writes)
    result = {
        "settings": {"source_revision": args.revision, "build": args.build_description,
                     "platform": platform.platform(), "affinity_cpus": len(os.sched_getaffinity(0)),
                     "cpu_model": next(line.split(":", 1)[1].strip() for line in
                                       Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")),
                     "filesystem": subprocess.check_output(["findmnt", "-no", "FSTYPE,OPTIONS", "-T", root],
                                                           text=True).strip(),
                     "paced_seconds": args.seconds, "seed": SEED, "batch": BATCH,
                     "campaigns": CAMPAIGNS, "minutes": MINUTES, "duplicate_probability": 0.08,
                     "late_probability": 0.12, "write_requests_per_second": WRITE_RATE,
                     "read_requests_per_second": READ_RATE, "write_workers": WRITERS,
                     "read_workers": READERS, "http_threads": THREADS, "pending_writes": PENDING,
                     "query_mix": "80% five-minute, 10% sixty-minute, 10% full range",
                     "wal_sync": "one per admitted request"},
        "writes": summarize(writes), "reads": summarize(reads),
        "offered_writes": len(writes), "admitted_writes": sum(row["status"] == 200 for row in writes),
        "offered_records": len(writes) * BATCH, "accepted_events": accepted,
        "accepted_events_per_paced_second": accepted / args.seconds,
        "duplicate_records": sum(row["duplicate"] for row in writes),
        "peak_rss_kib": max(row["peak_rss_kib"] for row in samples),
        "final_storage": samples[-1], "checkpoint_duration_us": [row["duration_us"] for row in checkpoints],
        "initial_ready_ms": restarts[0], "midpoint_restart_ready_ms": restarts[1],
        "final_restart_ready_ms": final_ready, "verified_windows": len(holdout),
        "capacity": capacity_probe(args.binary.resolve(), root),
    }
    (root / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    with gzip.open(root / "raw.json.gz", "wt", encoding="utf-8") as stream:
        json.dump({"samples": samples, "writes": writes, "reads": reads, "checkpoints": checkpoints,
                   "oracle_windows": holdout, "oracle_counts": expected}, stream)
    print(f"PASS: {len(holdout)} recovered windows match DuckDB; {accepted} accepted events")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--build-description", required=True)
    args = parser.parse_args()
    if args.seconds < 6:
        parser.error("--seconds must be at least 6")
    run(args)


if __name__ == "__main__":
    main()
