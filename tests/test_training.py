from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from pharma_workbench import db, reconcile
from pharma_workbench.errors import MigrationError
from pharma_workbench.training import migrate_training


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


class TrainingRuleTests(unittest.TestCase):
    def test_six_rules_and_reference_date(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_csv(
                root / "员工名册.csv",
                ["员工编号", "部门"],
                [["E001", "质量"], ["E002", "运营"]],
            )
            write_csv(
                root / "培训记录.csv",
                ["员工编号", "课程", "版本", "截止日", "完成标记"],
                [
                    ["", "SOP01", "V1", "2026-12-01", "Y"],
                    ["E999", "SOP01", "V1", "2026-12-01", "Y"],
                    ["E001", "SOP01", "V1", "2026-02-30", "Y"],
                    ["E001", "SOP01", "V1", "2026-12-01", "?"],
                    ["E001", "SOP01", "V1", "2026-12-01", "Y"],
                    ["E001", "SOP01", "V1", "2026-12-01", "Y"],
                    ["E001", "SOP01", "V1", "2026-12-02", "N"],
                    [" e002 ", "SOP02", "V1", "2026-12-16", "N"],
                    ["E002", "SOP03", "V1", "2026-12-15", "N"],
                    ["E002", "SOP04", "V1", "2026-12-17", "Y"],
                ],
            )

            conn = db.connect(root / "test.db")
            db.init_schema(conn)
            try:
                result = migrate_training(conn, raw_dir=root, reference_date="2026-12-16")
            finally:
                conn.close()

            self.assertEqual(result.raw_rows, 10)
            self.assertEqual(result.accepted_rows, 4)
            self.assertEqual(result.rejected_rows, 6)
            self.assertEqual(result.table_counts["employee"], 2)
            self.assertEqual(result.table_counts["training_record"], 4)

            conn = db.connect(root / "test.db")
            try:
                rules = reconcile._rule_counts(conn, "training", result.run_id)
                counts = {item["rule_id"]: item["count"] for item in rules}
                self.assertEqual(
                    counts,
                    {
                        "TR-01": 1,
                        "TR-02": 1,
                        "TR-03": 1,
                        "TR-04": 1,
                        "TR-05": 1,
                        "TR-06": 1,
                    },
                )
                status = reconcile.training_status_counts(conn, "2026-12-16")
                self.assertEqual(
                    status, {"completed": 2, "overdue": 1, "pending": 1}
                )
                items, total = reconcile.query_exceptions(conn, "training")
                self.assertEqual(total, 6)
                self.assertEqual([item["line_number"] for item in items], [2, 3, 4, 5, 7, 8])
                self.assertEqual(items[0]["raw"][0], "")
            finally:
                conn.close()

    def test_committed_training_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            conn = db.connect(Path(temp) / "test.db")
            db.init_schema(conn)
            try:
                result = migrate_training(conn, raw_dir=db.RAW_DIR)
                self.assertEqual(
                    (result.raw_rows, result.accepted_rows, result.rejected_rows),
                    (1000, 940, 60),
                )
                self.assertEqual(result.table_counts["employee"], 200)
                self.assertEqual(result.table_counts["training_record"], 940)
                self.assertEqual(
                    reconcile.training_status_counts(conn, "2026-12-16"),
                    {"completed": 537, "overdue": 202, "pending": 201},
                )
                rules = reconcile._rule_counts(conn, "training", result.run_id)
                counts = {item["rule_id"]: item["count"] for item in rules}
                self.assertEqual(counts, {f"TR-0{i}": 10 for i in range(1, 7)})
                _, total = reconcile.query_exceptions(conn, "training", page_size=100)
                self.assertEqual(total, 60)
                _, records = reconcile.query_training_records(conn, page_size=100)
                self.assertEqual(records, 940)
            finally:
                conn.close()

    def test_bad_header_and_duplicate_roster_fail_fast(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_csv(
                root / "员工名册.csv",
                ["员工编号", "部门"],
                [["E001", "质量"], ["E001", "运营"]],
            )
            write_csv(
                root / "培训记录.csv",
                ["员工编号", "课程", "版本", "截止日", "完成标记"],
                [["E001", "SOP01", "V1", "2026-12-01", "Y"]],
            )
            conn = db.connect(root / "test.db")
            db.init_schema(conn)
            try:
                with self.assertRaises(MigrationError):
                    migrate_training(conn, raw_dir=root)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
