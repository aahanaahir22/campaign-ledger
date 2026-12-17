"""Verify hosted report requests against the recorded capture and Excel export."""
import io
import json
from pathlib import Path
import unittest

from openpyxl import load_workbook

from marketing.demo import dataset
from marketing.report_http import report_response


class MarketingHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        events, cls.snapshot = dataset()
        cls.events = tuple(map(json.dumps, events))

    def report(self, query=""):
        status, body, _, _ = report_response(self.events, self.snapshot, query)
        self.assertEqual(status, 200, body[:200])
        return json.loads(body)

    def test_default_matches_committed_replay(self):
        replay = json.loads(Path("showcase/marketing/data/last.json").read_text())
        report = self.report()
        for field in ("summary", "campaigns", "trend", "funnel", "attribution", "experiments"):
            self.assertEqual(report[field], replay[field])
        self.assertEqual(report["budget"]["scenarios"], replay["budget"]["scenarios"])

    def test_filtered_workbook_and_unsupported_spend(self):
        query = "start=2026-11-23&end=2026-11-30&model=first&device=Mobile"
        report = self.report(query)
        self.assertIsNone(report["summary"]["spend"])
        self.assertIsNone(report["budget"])
        status, body, _, attachment = report_response(self.events, self.snapshot, query, excel=True)
        self.assertEqual(status, 200)
        self.assertTrue(attachment)
        sheet = load_workbook(io.BytesIO(body), data_only=True)["Executive summary"]
        values = dict(zip(*(list(sheet.values)[:2])))
        self.assertEqual(values["Clicks"], report["summary"]["clicks"])
        self.assertEqual(values["Model"], "first")

    def test_budget_validation_preserves_report_and_baseline(self):
        report = self.report("budget=1&cap=0")
        self.assertIn("infeasible", report["budget"]["error"])
        self.assertEqual(report["budget"]["baseline"], {"start": "2026-11-23", "end": "2026-11-30"})
        status, _, _, _ = report_response(self.events, self.snapshot, "model=invalid")
        self.assertEqual(status, 400)


if __name__ == "__main__":
    unittest.main()
