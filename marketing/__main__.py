"""Build a reproducible replay or serve a local, filterable dashboard."""
import argparse
import json
import subprocess
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .analysis import Analysis, MODELS
from .demo import generate
from .workbook import workbook

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "showcase" / "marketing"


def engine_call(engine, directory, *args):
    return subprocess.run([str(engine), "--dir", str(directory), *args], check=True,
                          text=True, capture_output=True).stdout


def load(args):
    engine = args.engine.resolve()
    directory = args.ledger_dir or args.data / "ledger"
    if args.seed:
        if args.ledger_dir or args.companion:
            raise ValueError("--seed uses a managed demo ledger and companion file")
        generate(args.data)
        result = json.loads(engine_call(engine, directory, "ingest", str(args.data / "events.ndjson")))
        if result["invalid"] or result["conflicting"]:
            raise ValueError(f"seed input rejected: {result}")
        if result["accepted"] or not (directory / "checkpoint.bin").exists():
            engine_call(engine, directory, "checkpoint")
    path = args.companion or args.data / "marketing.json"
    snapshot = json.loads(path.read_text())
    return engine, directory, snapshot


def report_json(report):
    return json.dumps(report, allow_nan=False, separators=(",", ":")).encode()


def serve(args, engine, directory, snapshot):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *handler_args):
            super().__init__(*handler_args, directory=str(SITE))

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path not in {"/api/report", "/api/report.xlsx"}:
                if url.path == "/api/mode":
                    return self.respond(200, b'{"live":true}', "application/json")
                return super().do_GET()
            params = {key: values[0] for key, values in parse_qs(url.query).items()}
            try:
                analysis = Analysis(engine_call(engine, directory, "export").splitlines(), snapshot)
                try:
                    report = analysis.report(params)
                finally:
                    analysis.db.close()
                if url.path.endswith(".xlsx"):
                    self.respond(200, workbook(report),
                                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", True)
                else:
                    self.respond(200, report_json(report), "application/json")
            except (ValueError, OverflowError) as exc:
                self.respond(400, report_json(dict(error=str(exc))), "application/json")
            except subprocess.CalledProcessError:
                self.respond(503, b'{"error":"Ledger is unavailable or busy. Retry the report."}', "application/json")

        def respond(self, status, content, content_type, attachment=False):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if attachment:
                self.send_header("Content-Disposition", 'attachment; filename="campaign-ledger.xlsx"')
            self.end_headers()
            self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Campaign Ledger dashboard: http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("serve", "replay", "report"))
    parser.add_argument("--engine", type=Path, default=Path("build/campaign-ledger"))
    parser.add_argument("--data", type=Path, default=Path("demo-output/marketing"))
    parser.add_argument("--ledger-dir", type=Path)
    parser.add_argument("--companion", type=Path)
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--output", type=Path, default=SITE / "data")
    parser.add_argument("--filters", default="{}", help="JSON object for the SQL-backed report")
    args = parser.parse_args()
    engine, directory, snapshot = load(args)
    if args.command == "serve":
        return serve(args, engine, directory, snapshot)

    analysis = Analysis(engine_call(engine, directory, "export").splitlines(), snapshot)
    if args.command == "report":
        print(json.dumps(analysis.report(json.loads(args.filters)), indent=2, allow_nan=False))
        return
    args.output.mkdir(parents=True, exist_ok=True)
    for model in MODELS:
        report = analysis.report(dict(model=model))
        (args.output / f"{model}.json").write_bytes(report_json(report))
        (args.output / f"{model}.xlsx").write_bytes(workbook(report))


if __name__ == "__main__":
    main()
