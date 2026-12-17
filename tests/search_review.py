"""Reconcile synthetic search performance independently of the SQL projection."""
import sqlite3
import unittest
from collections import Counter

from marketing.search_review import fixture, metrics, report, summarize


class SearchReview(unittest.TestCase):
    def setUp(self):
        self.delivery, self.bookings = fixture()

    def test_deterministic_unique_inputs(self):
        self.assertEqual((self.delivery, self.bookings), fixture())
        self.assertEqual(len(self.delivery), 45)
        self.assertEqual(len({row["row_id"] for row in self.delivery}), len(self.delivery))
        self.assertEqual(len({row["booking_id"] for row in self.bookings}), len(self.bookings))

    def test_duplicate_keys_raise(self):
        with self.assertRaises(sqlite3.IntegrityError):
            report(self.delivery + self.delivery[:1], self.bookings)
        with self.assertRaises(sqlite3.IntegrityError):
            report(self.delivery, self.bookings + self.bookings[:1])

    def test_maturity_and_late_bookings(self):
        rows = report(self.delivery, self.bookings)
        terms = summarize(rows, "term_key")
        cases = [(key, terms[key]["spend_cents"], terms[key]["clicks"], terms[key]["bookings_initial"])
                 for key in ("S02", "S03", "S04")]
        self.assertEqual(cases, [("S02", 70000, 350, 35), ("S03", 52000, 200, 3), ("S04", 28000, 140, 0)])
        self.assertEqual(terms["S03"]["bookings_final"], 20)
        self.assertEqual(terms["S03"]["value_final_cents"], 230000)
        self.assertEqual(Counter(row["maturity"] for row in rows), {"Mature": 42, "Immature": 3})
        self.assertAlmostEqual(terms["S02"]["cpa"], 20)
        self.assertIsNone(terms["S04"]["cpa"])

    def test_reconciliation(self):
        rows = report(self.delivery, self.bookings)
        for grain in ("term_key", "campaign", "segment"):
            groups = summarize(rows, grain)
            self.assertEqual(sum(row["spend_cents"] for row in groups.values()), 271800)
            self.assertEqual(sum(row["clicks"] for row in groups.values()), 1522)
            self.assertEqual(sum(row["bookings_initial"] for row in groups.values()), 115)
            self.assertEqual(sum(row["value_initial_cents"] for row in groups.values()), 1428500)
        unclassified = [row for row in rows if not row["search_term"]]
        self.assertEqual({row["segment"] for row in unclassified}, {"Unclassified"})
        self.assertEqual(sum(row["spend_cents"] for row in unclassified), 10400)

    def test_zero_and_unavailable_denominators(self):
        self.assertEqual(metrics(0, 3, 9, 2, 800), {"cpa": 0, "roas": None, "ctr": 1 / 3, "cpc": 0})
        self.assertIsNone(metrics(1200, 3, 9, 0, 0)["cpa"])
        self.assertEqual(metrics(1200, 3, 9, 0, 0)["roas"], 0)
        self.assertIsNone(metrics(None, 3, 9, 2, 800)["cpa"])


if __name__ == "__main__":
    unittest.main()
