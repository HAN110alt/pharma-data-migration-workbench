"""规模基准：临时生成 5 万条培训记录，再加上已有的拜访数据。

临时数据只放在系统临时目录，不写入仓库。
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pharma_workbench import db  # noqa: E402
from pharma_workbench.training import migrate_training  # noqa: E402
from pharma_workbench.visits import migrate_visits  # noqa: E402


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def generate_training_rows(raw_dir: Path, rows: int, employees: int = 1000) -> None:
    write_csv(
        raw_dir / "员工名册.csv",
        ["员工编号", "部门"],
        [[f"E{index:04d}", ["质量", "运营", "培训", "行政"][index % 4]] for index in range(1, employees + 1)],
    )
    data: list[list[str]] = []
    for index in range(rows):
        employee = f"E{index % employees + 1:04d}"
        course = f"SOP0{1 + (index // employees) % 10}"
        version = f"V{1 + index // (employees * 10)}"
        due = f"2026-12-{1 + index * 13 % 28:02d}"
        completed = "Y" if index % 7 < 4 else "N"
        data.append([employee, course, version, due, completed])
    write_csv(
        raw_dir / "培训记录.csv",
        ["员工编号", "课程", "版本", "截止日", "完成标记"],
        data,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="迁移性能基准")
    parser.add_argument("--training-rows", type=int, default=50000)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="pharma-bench-") as temp:
        temp_path = Path(temp)
        raw_dir = temp_path / "raw"
        raw_dir.mkdir()

        generate_training_rows(raw_dir, args.training_rows)
        for name in ("hcp.csv", "rep.csv", "visit.csv"):
            shutil.copy2(BASE_DIR / "data" / "raw" / name, raw_dir / name)

        conn = db.connect(temp_path / "bench.db")
        db.init_schema(conn)
        try:
            training = migrate_training(conn, raw_dir=raw_dir, reference_date="2026-12-16")
            visits = migrate_visits(conn, raw_dir=raw_dir)
        finally:
            conn.close()

    print(f"培训：原始 {training.raw_rows}，接收 {training.accepted_rows}，拒绝 {training.rejected_rows}，{training.duration_ms} ms")
    print(f"拜访：原始 {visits.raw_rows}，接收 {visits.accepted_rows}，拒绝 {visits.rejected_rows}，{visits.duration_ms} ms")
    print(f"合计：{training.raw_rows + visits.raw_rows} 行，{training.duration_ms + visits.duration_ms} ms")


if __name__ == "__main__":
    main()
