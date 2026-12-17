"""Report endpoints shared by the local ledger and the hosted demo."""
import json
from urllib.parse import parse_qs

from .analysis import Analysis
from .workbook import workbook

JSON = "application/json"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def report_json(report):
    return json.dumps(report, allow_nan=False, separators=(",", ":")).encode()


def report_response(events, snapshot, query, excel=False):
    try:
        params = {key: values[0] for key, values in parse_qs(query, max_num_fields=20).items()}
        analysis = Analysis(events, snapshot)
        try:
            report = analysis.report(params)
        finally:
            analysis.db.close()
    except (ValueError, OverflowError) as exc:
        return 400, report_json(dict(error=str(exc))), JSON, False
    if excel:
        return 200, workbook(report), XLSX, True
    return 200, report_json(report), JSON, False
