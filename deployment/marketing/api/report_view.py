"""Interactive reports from the versioned, synthetic Campaign Ledger dataset."""
from functools import lru_cache
from http.server import BaseHTTPRequestHandler
import json
from urllib.parse import parse_qs, urlsplit

from marketing_core.demo import dataset
from marketing_core.report_http import JSON, report_response


@lru_cache(maxsize=1)
def seeded_inputs():
    events, snapshot = dataset()
    return tuple(map(json.dumps, events)), snapshot


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urlsplit(self.path).query
        try:
            view = parse_qs(query, max_num_fields=20).get("view", ["report"])[0]
        except ValueError:
            self.respond(400, b'{"error":"Too many report filters."}', JSON)
            return
        if view == "mode":
            self.respond(200, b'{"live":true,"source":"seed"}', JSON)
        elif view in {"report", "report.xlsx"}:
            self.respond(*report_response(*seeded_inputs(), query, excel=view.endswith(".xlsx")))
        else:
            self.respond(404, b'{"error":"Unknown marketing report."}', JSON)

    def respond(self, status, body, content_type, attachment=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if attachment or status != 200 else
                         "public, max-age=60, s-maxage=600")
        self.send_header("X-Content-Type-Options", "nosniff")
        if attachment:
            self.send_header("Content-Disposition", 'attachment; filename="campaign-ledger.xlsx"')
        self.end_headers()
        self.wfile.write(body)
