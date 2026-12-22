"""Verify ledger recovery against historical ecommerce clickstream observations.

No impressions or conversions are fabricated. The source only records dates;
midnight UTC is an explicit day-bucketing convention, not observed click time.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import pathlib
import signal
import sqlite3
import subprocess
import tempfile

DAY = 86_400_000
SOURCE = "https://doi.org/10.24432/C5QK7X"


def read_clicks(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        rows = []
        for index, row in enumerate(reader, start=1):
            day = dt.datetime(int(row["year"]), int(row["month"]), int(row["day"]),
                              tzinfo=dt.timezone.utc)
            category = int(row["page 1 (main category)"])
            if not 1 <= category <= 4:
                raise ValueError(f"unknown category on row {index}")
            rows.append((index, f"category-{category}", int(day.timestamp()) * 1000))
        if not rows:
            raise ValueError("empty dataset")
        return rows


def run(binary, source, expected_rows, output, provenance):
    rows = read_clicks(source)
    if len(rows) != expected_rows:
        raise ValueError(f"expected {expected_rows} source records, got {len(rows)}")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    def invoke(directory, *args, crash=False):
        env = os.environ.copy()
        env.pop("CAMPAIGN_LEDGER_TEST_CRASH", None)
        if crash:
            env["CAMPAIGN_LEDGER_TEST_CRASH"] = "after-log-sync"
        result = subprocess.run([str(binary), "--dir", str(directory), *map(str, args)],
                                env=env, capture_output=True, text=True, timeout=180)
        if crash:
            assert result.returncode == -signal.SIGKILL and not result.stdout, result
            return
        if result.returncode:
            raise RuntimeError(result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]
    with tempfile.TemporaryDirectory(prefix="ledger-uci-") as tmp:
        root = pathlib.Path(tmp)
        db = root / "ledger"
        mid = len(rows) // 2
        if len(rows) < 200:
            raise ValueError("at least 200 rows needed for recovery test")
        files = [root / "first.ndjson", root / "second.ndjson"]
        for target, subset in zip(files, (rows[:mid], rows[mid:])):
            with target.open("w") as file:
                for idx, category, timestamp in subset:
                    file.write(json.dumps({"event_id": f"uci553-{idx}", "campaign_id": category,
                                           "event_type": "click", "event_time_ms": timestamp}) + "\n")
        [first] = invoke(db, "ingest", files[0])
        assert first == dict(accepted=mid, duplicate=0, conflicting=0, invalid=0), first
        invoke(db, "checkpoint")
        invoke(db, "ingest", files[1], "--batch-size", 100, crash=True)
        [retry] = invoke(db, "ingest", files[1], "--batch-size", 100)
        assert retry == dict(accepted=len(rows)-mid-100, duplicate=100, conflicting=0, invalid=0), retry
        invoke(db, "checkpoint")
        for target, count in zip(files, (mid, len(rows)-mid)):
            [again] = invoke(db, "ingest", target)
            assert again == dict(accepted=0, duplicate=count, conflicting=0, invalid=0), again
        days = sorted({stamp for _, _, stamp in rows})
        categories = sorted({category for _, category, _ in rows})
        requests = [[c, d, d+DAY] for c in categories for d in days]
        requests += [[c, days[0], days[-1]+DAY] for c in categories + ["missing"]]
        request_file = root / "queries.ndjson"
        request_file.write_text("".join(json.dumps(query)+"\n" for query in requests))
        # Independent direct aggregation of source rows, without reading the
        # ledger's generated NDJSON or recovered state.
        with sqlite3.connect(":memory:") as oracle:
            oracle.execute("CREATE TABLE clicks (source_row INTEGER PRIMARY KEY, category TEXT, day_ms INTEGER)")
            oracle.executemany("INSERT INTO clicks VALUES (?, ?, ?)", rows)
            oracle.execute("CREATE INDEX ix_clicks ON clicks(category, day_ms)")
            expected = [{"impressions": 0, "clicks": oracle.execute(
                "SELECT COUNT(*) FROM clicks WHERE category=? AND day_ms>=? AND day_ms<?",
                query).fetchone()[0], "conversions": 0, "ctr": None} for query in requests]
        actual = invoke(db, "query-many", request_file)
        assert actual == expected, "aggregate mismatch"
        [stats] = invoke(db, "stats")
        assert stats["unique_events"] == len(rows), stats
        result = {"source": SOURCE, "source_provenance": provenance,
                  "source_csv_sha256": digest, "historical_click_records": len(rows),
                  "distinct_category_proxies": len(categories), "distinct_observed_dates": len(days),
                  "verified_query_windows": len(requests), "matching_query_windows": len(actual),
                  "acknowledged_unique_events": stats["unique_events"],
                  "duplicates_after_crash": retry["duplicate"], "duplicate_only_replay": len(rows),
                  "injected_process_kills": 1, "ctr_available": False,
                  "scope": "historical click replay; day resolution; categories are campaign proxies; not organic traffic or ad-attribution evidence"}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, sort_keys=True)+"\n")
        print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=pathlib.Path)
    parser.add_argument("source", type=pathlib.Path)
    parser.add_argument("--expected-rows", required=True, type=int)
    parser.add_argument("--provenance", required=True)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    args = parser.parse_args()
    run(args.binary.resolve(), args.source, args.expected_rows, args.output, args.provenance)
