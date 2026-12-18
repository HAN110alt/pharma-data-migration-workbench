# -*- coding: utf-8 -*-
"""生成医药代表拜访模拟数据。

所有数据均为合成数据，仅用于本地演示，不包含真实个人信息。
运行方式：
    python scripts/generate_visits.py
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"

RANDOM_SEED = 42
HCP_COUNT = 200
REP_COUNT = 25
VISIT_COUNT = 2000

SPECIALTIES = ["心内科", "神经内科", "肿瘤科", "内分泌科", "呼吸科", "消化科"]
REGIONS = ["华东", "华南", "华北", "西南"]
VISIT_TYPES = ["拜访", "电话", "会议"]

# 被故意弄脏的行，索引从 0 开始。用于让迁移脚本有真实的清洗对象。
HCP_MISSING_NAME = (4, 16, 28)
HCP_MISSING_HOSPITAL = (40, 52)
HCP_BAD_TIER = (64, 76, 88)
HCP_DUPLICATE_ID = (100, 112, 124)

REP_MISSING_NAME = (3,)
REP_BAD_REGION = (8,)
REP_BAD_DATE = (13,)
REP_DUPLICATE_ID = (19,)

VISIT_MISSING_DATE = range(1699, 1719)
VISIT_BAD_DATE = range(1719, 1739)
VISIT_BAD_REP = range(1739, 1754)
VISIT_BAD_HCP = range(1754, 1769)
VISIT_BAD_TYPE = range(1769, 1779)
VISIT_BAD_DURATION_ZERO = range(1779, 1784)
VISIT_BAD_DURATION_TEXT = range(1784, 1789)
VISIT_DUPLICATE_ID = range(1789, 1799)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    """用 UTF-8 BOM 写 CSV，方便 Excel 直接打开。"""
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _valid_hcp_ids() -> list[str]:
    """返回清洗后会成功入库的医生编号，供拜访数据引用。"""
    excluded = (
        set(HCP_MISSING_NAME)
        | set(HCP_MISSING_HOSPITAL)
        | set(HCP_BAD_TIER)
        | set(HCP_DUPLICATE_ID)
    )
    return [
        f"HCP{index:03d}"
        for index in range(1, HCP_COUNT + 1)
        if (index - 1) not in excluded
    ]


def _valid_rep_ids() -> list[str]:
    """返回清洗后会成功入库的代表编号，供拜访数据引用。"""
    excluded = (
        set(REP_MISSING_NAME)
        | set(REP_BAD_REGION)
        | set(REP_BAD_DATE)
        | set(REP_DUPLICATE_ID)
    )
    return [
        f"R{index:03d}"
        for index in range(1, REP_COUNT + 1)
        if (index - 1) not in excluded
    ]


def generate_hcp_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for index in range(1, HCP_COUNT + 1):
        rows.append(
            {
                "hcp_id": f"HCP{index:03d}",
                "hcp_name": f"示例医生{index:03d}",
                "hospital": f"示例医院{(index - 1) % 20 + 1:02d}",
                "specialty": random.choice(SPECIALTIES),
                "tier": random.choices(["A", "B", "C"], weights=[25, 45, 30], k=1)[0],
            }
        )

    # 部分正常数据带首尾空格，用来测试迁移时的去空格处理。
    for index in range(0, len(rows), 37):
        rows[index]["hcp_name"] = "  " + rows[index]["hcp_name"] + "  "

    for index in HCP_MISSING_NAME:
        rows[index]["hcp_name"] = "   "
    for index in HCP_MISSING_HOSPITAL:
        rows[index]["hospital"] = ""
    for index in HCP_BAD_TIER:
        rows[index]["tier"] = "D"
    for index, source in zip(HCP_DUPLICATE_ID, (0, 1, 2)):
        rows[index]["hcp_id"] = rows[source]["hcp_id"]
    return rows


def generate_rep_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for index in range(1, REP_COUNT + 1):
        hire_date = date(2020, 1, 1) + timedelta(days=random.randrange(0, 2000))
        row_index = index - 1
        if row_index % 5 == 0:
            date_text = hire_date.strftime("%Y/%m/%d")
        elif row_index % 7 == 0:
            date_text = hire_date.strftime("%Y%m%d")
        else:
            date_text = hire_date.strftime("%Y-%m-%d")
        rows.append(
            {
                "rep_id": f"R{index:03d}",
                "rep_name": f"示例代表{index:02d}",
                "region": random.choice(REGIONS),
                "hire_date": date_text,
            }
        )

    for index in REP_MISSING_NAME:
        rows[index]["rep_name"] = ""
    for index in REP_BAD_REGION:
        rows[index]["region"] = "西北"
    for index in REP_BAD_DATE:
        rows[index]["hire_date"] = "2024-02-30"
    for index in REP_DUPLICATE_ID:
        rows[index]["rep_id"] = rows[0]["rep_id"]
    return rows


def generate_visit_rows() -> list[dict[str, str]]:
    hcp_ids = _valid_hcp_ids()
    rep_ids = _valid_rep_ids()
    rows: list[dict[str, str]] = []
    for index in range(1, VISIT_COUNT + 1):
        visit_date = date(2026, 1, 1) + timedelta(days=random.randrange(0, 334))
        row_index = index - 1
        if row_index % 25 == 0:
            date_text = visit_date.strftime("%Y/%m/%d")
        elif row_index % 40 == 0:
            date_text = visit_date.strftime("%Y%m%d")
        else:
            date_text = visit_date.strftime("%Y-%m-%d")
        rows.append(
            {
                "visit_id": f"V{index:06d}",
                "rep_id": random.choice(rep_ids),
                "hcp_id": random.choice(hcp_ids),
                "visit_date": date_text,
                "visit_type": random.choice(VISIT_TYPES),
                "duration_min": str(random.randint(10, 120)),
            }
        )

    for index in VISIT_MISSING_DATE:
        rows[index]["visit_date"] = ""
    for index in VISIT_BAD_DATE:
        rows[index]["visit_date"] = "2026-02-30" if index % 2 == 0 else "2026/13/01"
    for index in VISIT_BAD_REP:
        rows[index]["rep_id"] = "R999"
    for index in VISIT_BAD_HCP:
        rows[index]["hcp_id"] = "HCP999"
    for index in VISIT_BAD_TYPE:
        rows[index]["visit_type"] = "培训"
    for index in VISIT_BAD_DURATION_ZERO:
        rows[index]["duration_min"] = "0"
    for index in VISIT_BAD_DURATION_TEXT:
        rows[index]["duration_min"] = "abc"
    for index, source in zip(VISIT_DUPLICATE_ID, range(10)):
        rows[index]["visit_id"] = rows[source]["visit_id"]
    return rows


def main() -> None:
    random.seed(RANDOM_SEED)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    hcp_rows = generate_hcp_rows()
    rep_rows = generate_rep_rows()
    visit_rows = generate_visit_rows()

    _write_csv(
        RAW_DIR / "hcp.csv",
        ["hcp_id", "hcp_name", "hospital", "specialty", "tier"],
        hcp_rows,
    )
    _write_csv(
        RAW_DIR / "rep.csv",
        ["rep_id", "rep_name", "region", "hire_date"],
        rep_rows,
    )
    _write_csv(
        RAW_DIR / "visit.csv",
        ["visit_id", "rep_id", "hcp_id", "visit_date", "visit_type", "duration_min"],
        visit_rows,
    )

    print(f"原始数据已生成：hcp {len(hcp_rows)} 行，rep {len(rep_rows)} 行，visit {len(visit_rows)} 行")
    print(f"输出目录：{RAW_DIR}")


if __name__ == "__main__":
    main()
