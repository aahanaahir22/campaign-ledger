#!/usr/bin/env bash
set -euo pipefail

repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
work="$(mktemp -d -t campaign-ledger-verification.XXXXXXXX)"
trap 'rm -rf -- "$work"' EXIT
trap 'printf "FAIL: Campaign Ledger verification failed\n" >&2' ERR

if [[ -n "${LEDGER_VERIFY_PYTHON:-}" ]]; then
    python="$(command -v "$LEDGER_VERIFY_PYTHON")"
else
    python3 -m venv "$work/venv"
    python="$work/venv/bin/python"
    "$python" -m pip install -r "$repo/requirements.txt"
fi

cmake -S "$repo" -B "$work/build" -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE="$python"
cmake --build "$work/build" --parallel "${LEDGER_BUILD_JOBS:-2}"
ctest --test-dir "$work/build" --output-on-failure
"$python" "$repo/scripts/http_demo.py" "$work/build/campaign-ledger-http"
printf 'PASS: Campaign Ledger release verification completed\n'
