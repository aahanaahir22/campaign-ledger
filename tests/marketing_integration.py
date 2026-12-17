"""Integration tests for reproducible marketing SQL, recovery, and workbook totals."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from marketing.__main__ import engine_call
from marketing.analysis import Analysis, MODELS
from marketing.demo import generate
from marketing.planning import allocation
from marketing.workbook import workbook

ENGINE = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 else ROOT / "build/campaign-ledger"


class MarketingIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.directory = Path(cls.temp.name)
        generate(cls.directory)
        cls.ledger = cls.directory / "ledger"
        cls.input = cls.directory / "events.ndjson"
        cls.meta = json.loads((cls.directory / "marketing.json").read_text())
        cls.accepted = json.loads(engine_call(ENGINE, cls.ledger, "ingest", str(cls.input)))
        cls.exported = engine_call(ENGINE, cls.ledger, "export")
        cls.analysis = Analysis(cls.exported.splitlines(), cls.meta)
        cls.addClassCleanup(cls.analysis.db.close)
        cls.report = cls.analysis.report({})

    def test_metric_formulas(self):
        summary = self.report["summary"]
        self.assertEqual(summary["clicks"], 1190)
        self.assertEqual(summary["impressions"], 7140)
        self.assertEqual(summary["spend"], 8414)
        self.assertAlmostEqual(summary["ctr"], 1190 / 7140)
        self.assertAlmostEqual(summary["cpc"], 8414 / 1190)
        self.assertAlmostEqual(summary["cpm"], 8414 / 7140 * 1000)
        self.assertAlmostEqual(summary["cpa"], 8414 / 224)
        self.assertAlmostEqual(summary["cac"], 8414 / 215)
        self.assertAlmostEqual(summary["roas"], (21947 - 140) / 8414)
        empty = self.analysis.report({"campaign": "No matches"})
        self.assertEqual(empty["summary"], {})

    def test_attribution_reconciles_all_orders_and_revenue(self):
        lines = (self.analysis.report({"model": model}) for model in MODELS)
        for report in lines:
            totals = report["summary"]
            self.assertAlmostEqual(totals["orders"], report["coverage"]["observed_conversions"])
            self.assertAlmostEqual(totals["revenue"], 21947)
            self.assertAlmostEqual(sum(row["orders"] for row in report["campaigns"]), totals["orders"])
            self.assertAlmostEqual(sum(row["revenue"] for row in report["campaigns"]), totals["revenue"])
            self.assertTrue(any(row["name"] == "Unattributed" and row["orders"] == 2 for row in report["campaigns"]))
        compare = [row for row in self.report["attribution"] if row["name"] == "Prospecting Social"]
        by_model = {row["model"]: row["orders"] for row in compare}
        self.assertGreater(by_model["first"], by_model["linear"])
        self.assertGreater(by_model["linear"], by_model["last"])

    def test_filters_and_ordered_funnel(self):
        report = self.analysis.report({"device": "Mobile", "campaign": "Prospecting Social"})
        self.assertIsNone(report["summary"]["spend"])
        self.assertIsNone(report["summary"]["roas"])
        counts = [stage["count"] for stage in report["funnel"]["stages"]]
        self.assertGreater(counts[0], counts[1])
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(report["summary"]["clicks"], counts[0])

    def test_experiment_decisions(self):
        ship, hold, investigate = self.report["experiments"]
        self.assertEqual([ship["status"], hold["status"], investigate["status"]], ["Ship", "Hold", "Investigate"])
        self.assertAlmostEqual(ship["lift"], 83 / 400 - 48 / 400)
        self.assertAlmostEqual(ship["p"], .0011035989177842394)
        self.assertGreater(ship["interval"][0], .02)
        self.assertLess(investigate["srm_p"], .01)

    def test_budget_respects_constraints_and_experiment_gate(self):
        plan = self.report["budget"]
        for scenario in plan["scenarios"]:
            self.assertAlmostEqual(sum(row["proposed"] for row in scenario["rows"]), plan["total"])
            for row in scenario["rows"]:
                self.assertLessEqual(row["min"], row["proposed"])
                self.assertLessEqual(row["proposed"], row["max"])
        base = next(scenario for scenario in plan["scenarios"] if scenario["name"] == "Base")
        self.assertEqual({row["campaign"]: row["action"] for row in base["rows"]}["Retargeting Display"], "Investigate")
        params = self.analysis.filters({"start": "2026-11-23"})
        scorecard = self.analysis.scorecard(params, "campaign")
        ungated = allocation(scorecard, [], {})
        different = ungated["scenarios"][1]["rows"]
        self.assertTrue(any(row["campaign"] == "Retargeting Display" and row["action"] != "Investigate"
                            for row in different))
        self.assertIn("error", self.analysis.plan({"budget": "1234", "cap": "0"}))
        result = self.analysis.plan({"bounds": json.dumps({"Brand Search": {"max": "1450"}})})
        self.assertLessEqual(result["scenarios"][1]["rows"][0]["proposed"], 1450)

    def test_xlsx_matches_report(self):
        sheet = load_workbook(io.BytesIO(workbook(self.report)), data_only=True)["Executive summary"]
        values = dict(zip((cell.value for cell in sheet[1]), (cell.value for cell in sheet[2])))
        self.assertIsInstance(values["Spend"], (float, int))
        self.assertAlmostEqual(values["Spend"], self.report["summary"]["spend"])
        self.assertAlmostEqual(values["Roas"], self.report["summary"]["roas"])

    def test_missing_spend_does_not_become_zero(self):
        companion = self.meta | {"spend": self.meta["spend"][:-1]}
        analysis = Analysis(self.exported.splitlines(), companion)
        self.addCleanup(analysis.db.close)
        summary = analysis.report({})["summary"]
        self.assertIsNone(summary["cpc"])
        self.assertIsNone(summary["spend"])
        self.assertEqual(summary["clicks"], self.report["summary"]["clicks"])

    def test_restart_and_duplicate_replay_preserve_report(self):
        recovery = self.directory / "recovery"
        lines = self.input.read_text().splitlines(keepends=True)
        prefix = self.directory / "prefix.ndjson"
        suffix = self.directory / "suffix.ndjson"
        prefix.write_text("".join(lines[:1000]))
        suffix.write_text("".join(lines[1000:]))
        engine_call(ENGINE, recovery, "ingest", str(prefix))
        engine_call(ENGINE, recovery, "checkpoint")
        stopped = subprocess.run([str(ENGINE), "--dir", str(recovery), "ingest", str(suffix)],
                                 env=os.environ | {"CAMPAIGN_LEDGER_TEST_CRASH": "after-log-sync"},
                                 capture_output=True, check=False)
        self.assertLess(stopped.returncode, 0)
        retry = json.loads(engine_call(ENGINE, recovery, "ingest", str(self.input)))
        self.assertGreater(retry["duplicate"], 1000)
        self.assertEqual(engine_call(ENGINE, recovery, "export"), self.exported)
        recovered = Analysis(engine_call(ENGINE, recovery, "export").splitlines(), self.meta)
        self.addCleanup(recovered.db.close)
        self.assertEqual(recovered.report({}), self.report)


if __name__ == "__main__":
    unittest.main()
