from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pharma_workbench import db, reconcile
from pharma_workbench.visits import migrate_visits


class VisitMigrationTests(unittest.TestCase):
    def test_committed_visit_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            conn = db.connect(Path(temp) / "test.db")
            db.init_schema(conn)
            try:
                result = migrate_visits(conn, raw_dir=db.RAW_DIR)
                self.assertEqual(
                    (result.raw_rows, result.accepted_rows, result.rejected_rows),
                    (2225, 2110, 115),
                )
                self.assertEqual(result.table_counts["hcp"], 189)
                self.assertEqual(result.table_counts["rep"], 21)
                self.assertEqual(result.table_counts["visit"], 1900)
                self.assertEqual(len(db.foreign_key_violations(conn)), 0)

                rules = reconcile._rule_counts(conn, "visits", result.run_id)
                counts = {item["rule_id"]: item["count"] for item in rules}
                self.assertEqual(
                    counts,
                    {
                        "VR-01": 26,
                        "VR-02": 14,
                        "VR-03": 30,
                        "VR-04": 21,
                        "VR-06": 14,
                        "VR-07": 10,
                    },
                )
                _, exceptions = reconcile.query_exceptions(conn, "visits", page_size=1000)
                self.assertEqual(exceptions, 115)
                _, visits = reconcile.query_visits(conn, page_size=5)
                self.assertEqual(visits, 1900)
            finally:
                conn.close()

    def test_visit_queries(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            conn = db.connect(Path(temp) / "test.db")
            db.init_schema(conn)
            try:
                migrate_visits(conn, raw_dir=db.RAW_DIR)
                items, total = reconcile.query_visits(
                    conn, region="华东", tier="A", page_size=5
                )
                self.assertEqual(total, len(items) if total <= 5 else total)
                self.assertTrue(all(item["region"] == "华东" for item in items))
                self.assertTrue(all(item["tier"] == "A" for item in items))
                filters = {item["region"] for item in items}
                self.assertTrue(filters.issubset({"华东"}))
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
