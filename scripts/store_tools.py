"""Offline v1 migration and v2 backup/restore into a new destination."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path

from backup import checksum, fsync_directory, publish

INDEX = "index.v2.sqlite"
LEGACY = ("events.wal", "checkpoint.bin")
SEGMENT = re.compile(r"events-v2-(0|[1-9][0-9]*)\.wal\Z")


def run(binary, data, command, *args, stdout=subprocess.PIPE):
    return subprocess.run([binary, "--dir", data, command, *args], stdout=stdout,
                          stderr=subprocess.PIPE, text=True, timeout=300, check=True).stdout


def digest(binary, data, command):
    with tempfile.TemporaryFile() as output:
        run(binary, data, command, stdout=output)
        output.seek(0)
        return hashlib.file_digest(output, "sha256").hexdigest()


def identity(binary, data):
    return {name: digest(binary, data, command)
            for name, command in (("canonical_events", "export"), ("minute_buckets", "export-buckets"))}


def copy_locked(source, stage, legacy, restoring):
    fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if legacy:
            names = {name for name in LEGACY if (source / name).is_file()}
            if "events.wal" not in names or (source / INDEX).exists():
                raise ValueError("migration requires an unmixed v1 store")
        else:
            names = {path.name for path in source.iterdir()
                     if path.name == INDEX or SEGMENT.fullmatch(path.name)}
            if INDEX not in names or len(names) < 2 or (source / (INDEX + "-journal")).exists():
                raise ValueError("v2 requires the disk index and WAL after a clean shutdown; recover first")
        manifest = None
        if restoring:
            manifest = json.loads((source / "manifest.json").read_text())
            if manifest.get("format") != 2 or set(manifest.get("sha256", {})) != names:
                raise ValueError("backup file set does not match its manifest")
        if any((source / name).is_symlink() or not (source / name).is_file() for name in names):
            raise ValueError("backup source contains a nonregular storage entry")
        required = sum((source / name).stat().st_size for name in names)
        reserve = 1 << 20
        if shutil.disk_usage(stage).free < required * (4 if legacy else 2) + reserve:
            raise ValueError("destination has insufficient staging space")
        hashes = {}
        for name in sorted(names):
            expected = checksum(source / name)
            with (source / name).open("rb") as original, (stage / name).open("xb") as output:
                shutil.copyfileobj(original, output)
                output.flush()
                os.fsync(output.fileno())
            if checksum(stage / name) != expected or (manifest and manifest["sha256"][name] != expected):
                raise ValueError("copy or backup hash mismatch for " + name)
            hashes[name] = expected
        return hashes, manifest
    finally:
        os.close(fd)


def migrate(binary, source, target, staging):
    copied = staging / "v1"
    copied.mkdir()
    copy_locked(source, copied, legacy=True, restoring=False)
    stats = json.loads(run(binary, copied, "stats"))
    if stats["tail_bytes_removed"]:
        raise ValueError("recover the existing v1 store before migrating")
    expected = identity(binary, copied)
    checkpoint = copied / "checkpoint.bin"
    if checkpoint.exists():
        checkpoint.rename(copied / "checkpoint.verify")
        stats = json.loads(run(binary, copied, "stats"))
        if stats["tail_bytes_removed"] or identity(binary, copied) != expected:
            raise ValueError("v1 checkpoint and full WAL replay disagree")
    canonical = staging / "canonical.ndjson"
    with canonical.open("x") as output:
        run(binary, copied, "export", stdout=output)
    run(binary, target, "init-v2")
    receipt = json.loads(run(binary, target, "ingest", canonical))
    if receipt != {"accepted": stats["unique_events"], "conflicting": 0, "duplicate": 0, "invalid": 0}:
        raise ValueError("migration ingest does not match source")
    run(binary, target, "checkpoint")
    if identity(binary, target) != expected:
        raise ValueError("v2 event or aggregate digest differs from v1")
    return {"logical_sha256": expected, "source_format": 1, "events": receipt["accepted"]}


def verify(binary, target):
    db = sqlite3.connect((target / INDEX).as_uri() + "?mode=ro", uri=True)
    try:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("disk index integrity check failed")
        db.execute("PRAGMA temp_store=FILE")
        mismatch = db.execute("""
            WITH expected AS (
              SELECT campaign, ts - ((ts % 60000 + 60000) % 60000) AS minute,
                     type, count(*) AS count
              FROM events GROUP BY campaign, minute, type
            ), missing AS (
              SELECT * FROM expected EXCEPT SELECT * FROM buckets
            ), extra AS (
              SELECT * FROM buckets EXCEPT SELECT * FROM expected
            )
            SELECT EXISTS(SELECT 1 FROM missing) OR EXISTS(SELECT 1 FROM extra)
        """).fetchone()[0]
        if mismatch:
            raise ValueError("materialized buckets disagree with canonical events")
        lineage = db.execute("SELECT hex(identity),generation,offset FROM position WHERE id=1").fetchone()
        if lineage is None:
            raise ValueError("missing v2 store lineage")
    finally:
        db.close()
    return {"logical_sha256": identity(binary, target),
            "position": {"identity": lineage[0], "generation": lineage[1], "offset": lineage[2]}}


def transfer(mode, binary, source, destination):
    source = source.resolve(strict=True)
    destination = destination.parent.resolve(strict=True) / destination.name
    if destination.is_symlink() or destination.exists() or source in destination.parents:
        raise ValueError("destination must be a new directory outside the source")
    with tempfile.TemporaryDirectory(prefix=".campaign-ledger-v2-", dir=destination.parent) as tmp:
        staging = Path(tmp)
        target = staging / "store"
        target.mkdir()
        if mode == "migrate":
            metadata = migrate(binary, source, target, staging)
            hashes = {path.name: checksum(path) for path in target.iterdir() if path.is_file()}
        else:
            hashes, previous = copy_locked(source, target, legacy=False, restoring=mode == "restore")
            metadata = verify(binary, target)
            if previous and any(previous.get(key) != value for key, value in metadata.items()):
                raise ValueError("restore lineage or logical digest does not match")
            if any(not (target / name).exists() or checksum(target / name) != value for name, value in hashes.items()):
                raise ValueError("backup requires an already recovered and checkpointed v2 store")
        manifest = {"format": 2, "sha256": hashes, **metadata}
        with (target / "manifest.json").open("x") as output:
            json.dump(manifest, output, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        fsync_directory(target)
        publish(target, destination)
        return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("migrate", "backup", "restore"))
    for arg in ("binary", "source", "destination"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(transfer(args.mode, args.binary.resolve(), args.source, args.destination)))
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        detail = getattr(error, "stderr", None)
        parser.exit(1, f"{detail.strip() if detail else error}\n")
