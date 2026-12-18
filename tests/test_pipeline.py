from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from pharma_workbench import db, demo, pipeline, reconcile, reports


class PipelineTests(unittest.TestCase):
    def test_migrate_all_and_idempotent_rerun(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            conn = db.connect(Path(temp) / "test.db")
            db.init_schema(conn)
            try:
                first = pipeline.migrate_all(conn)
                self.assertEqual([item.run_id for item in first], [1, 2])
                first_overview = reconcile.overview(conn)
                self.assertTrue(all(item["passed"] for item in reconcile.uat_checks(conn)))

                second = pipeline.migrate_all(conn)
                self.assertEqual([item.run_id for item in second], [3, 4])
                second_overview = reconcile.overview(conn)

                self.assertEqual(
                    first_overview["training"]["run"]["raw_rows"],
                    second_overview["training"]["run"]["raw_rows"],
                )
                self.assertEqual(
                    first_overview["visits"]["run"]["accepted_rows"],
                    second_overview["visits"]["run"]["accepted_rows"],
                )
                self.assertEqual(len(reconcile.run_history(conn)), 4)
                self.assertEqual(second_overview["integrity"]["tables"]["visit"], 1900)
                self.assertTrue(all(item["passed"] for item in reconcile.uat_checks(conn)))
            finally:
                conn.close()

    def test_reports_and_static_demo(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            conn = db.connect(root / "test.db")
            db.init_schema(conn)
            try:
                pipeline.migrate_all(conn)
                workbook_path = reports.build_summary_workbook(conn, root / "summary.xlsx")
                demo_path = demo.build_static_demo(conn, root / "demo.html")
                log_path = reports.export_log_csv(conn, root / "log.csv")
            finally:
                conn.close()

            workbook = load_workbook(workbook_path, read_only=True)
            try:
                self.assertEqual(
                    workbook.sheetnames,
                    [
                        "总览",
                        "培训看板",
                        "培训异常",
                        "拜访看板",
                        "拜访异常",
                        "验收用例",
                        "规则说明",
                        "运行记录",
                    ],
                )
                self.assertEqual(workbook["培训异常"].max_row, 64)
                self.assertEqual(workbook["拜访异常"].max_row, 119)
            finally:
                workbook.close()

            demo_text = demo_path.read_text(encoding="utf-8")
            self.assertIn("药企数据迁移实施工作台", demo_text)
            self.assertIn("培训异常明细（60 条）", demo_text)
            self.assertIn("拜访拒绝明细（115 条）", demo_text)
            self.assertEqual(len(log_path.read_text(encoding="utf-8-sig").splitlines()), 176)


if __name__ == "__main__":
    unittest.main()
