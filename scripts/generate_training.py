"""生成培训台账的合成数据。

数据规律和旧培训项目保持一致：正常记录之外，每个 100 条的批次里
安排重复、冲突、无效日期、缺编号、无效标记和名册外各 1 条。
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


def generate_training(out_dir: Path = RAW_DIR) -> tuple[int, int]:
    """生成员工名册和培训记录，返回两个文件的数据行数。"""
    departments = ["质量", "运营", "培训", "行政"]
    employees = [
        [f"E{index:03d}", departments[(index - 1) % 4]] for index in range(1, 201)
    ]

    records: list[list[str]] = []
    for index in range(1000):
        records.append(
            [
                f"E{index % 200 + 1:03d}",
                f"SOP0{index // 200 + 1}",
                "V1",
                f"2026-12-{1 + index * 13 % 28:02d}",
                "Y" if index % 7 < 4 else "N",
            ]
        )

    # 每 100 条制造 6 条异常，让清洗规则有真实对象。
    for index in range(0, 1000, 100):
        records[index + 1][0] = f" {records[index + 1][0].lower()} "
        records[index + 3] = records[index + 2].copy()
        records[index + 5] = records[index + 4].copy()
        records[index + 5][4] = "N" if records[index + 4][4] == "Y" else "Y"
        records[index + 6][3] = "2026-02-30"
        records[index + 7][0] = ""
        records[index + 8][4] = "?"
        records[index + 9][0] = "E999"

    write_csv(
        out_dir / "员工名册.csv",
        ["员工编号", "部门"],
        employees,
    )
    write_csv(
        out_dir / "培训记录.csv",
        ["员工编号", "课程", "版本", "截止日", "完成标记"],
        records,
    )
    return len(employees), len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="生成培训台账合成数据")
    parser.add_argument("--out-dir", default=str(RAW_DIR), help="输出目录")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    employees, records = generate_training(out_dir)
    print(f"培训数据已生成：员工 {employees} 行，培训记录 {records} 行")
    print(f"输出目录：{out_dir}")


if __name__ == "__main__":
    main()
