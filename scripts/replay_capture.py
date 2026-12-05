"""Regenerate the static browser replay data from captured HTTP evidence."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Output directory from http_demo.py")
    parser.add_argument("benchmark", type=Path, help="Historical HTTP benchmark summary.json")
    args = parser.parse_args()
    replay = Path(__file__).resolve().parents[1] / "replay"
    evidence = json.loads((args.capture / "http-capture.json").read_text())
    evidence["benchmark"] = json.loads(args.benchmark.read_text())
    evidence["reproduce"] = "./scripts/verify-release.sh"
    raw = json.dumps(evidence, indent=2) + "\n"
    (replay / "http-evidence.json").write_text(raw)
    (replay / "http-capture.js").write_text("window.CAMPAIGN_CAPTURE = " + raw.rstrip() + ";\n")


if __name__ == "__main__":
    main()
