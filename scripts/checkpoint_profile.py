"""Measure the incremental resident-memory cost of publishing a checkpoint."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from http_client import Server, await_condition
from workload import generate, write_ndjson


def memory(pid):
    fields = {}
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        name, _, value = line.partition(":")
        if name in {"VmRSS", "VmHWM"}:
            fields[name] = int(value.split()[0])
    return fields


def prepare(args):
    root = args.output.resolve()
    root.mkdir()
    workload = root / "events.ndjson"
    write_ndjson(workload, generate(args.events, 8, 14_400, 0.08, 0.12, 1047))
    ingest = subprocess.run([args.cli.resolve(), "--dir", root / "source", "ingest", workload],
                            text=True, capture_output=True, check=True)
    (root / "seed-receipt.json").write_text(ingest.stdout)
    print(ingest.stdout.strip())


def measure(args):
    source = args.fixture.resolve() / "source"
    if (source / "checkpoint.bin").exists():
        raise ValueError("checkpoint profiling requires a WAL-only fixture")
    root = args.output.resolve()
    root.mkdir()
    samples = []
    for index in range(args.runs):
        data = root / f"store-{index}"
        shutil.copytree(source, data)
        log = root / f"checkpoint-{index}.log"
        with Server(args.http.resolve(), data, log) as server:
            before = memory(server.child.pid)
            server.checkpoint()
            await_condition(lambda: server.metrics()["campaign_ledger_checkpoints_total"] == 1,
                            timeout=60)
            after = memory(server.child.pid)
        checkpoint = next(record for line in log.read_text().splitlines()
                          if (record := json.loads(line)).get("event") == "checkpoint")
        sample = {"before": before, "after": after, "added_peak_kib": after["VmHWM"] - before["VmHWM"],
                  "checkpoint_bytes": (data / "checkpoint.bin").stat().st_size,
                  "duration_us": checkpoint["duration_us"]}
        shutil.rmtree(data)
        samples.append(sample)
        print(json.dumps(sample), flush=True)
    (root / "summary.json").write_text(json.dumps(samples, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="operation", required=True)
    setup = subcommands.add_parser("prepare")
    setup.add_argument("cli", type=Path)
    setup.add_argument("output", type=Path)
    setup.add_argument("--events", type=int, default=500_000)
    setup.set_defaults(func=prepare)
    probe = subcommands.add_parser("measure")
    probe.add_argument("http", type=Path)
    probe.add_argument("fixture", type=Path)
    probe.add_argument("output", type=Path)
    probe.add_argument("--runs", type=int, default=3)
    probe.set_defaults(func=measure)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
