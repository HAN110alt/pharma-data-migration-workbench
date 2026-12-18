"""医药代表拜访数据迁移：hcp / rep / visit 三张表。

先迁移医生和代表，再迁移拜访；每一行单独判断，遇到坏数据记录原因后继续。
"""

from __future__ import annotations

import csv
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from . import db
from .db import RunResult, log_rejection, start_run, finish_run
from .errors import MigrationError
from .rules import dataset_config

VALID_TIERS = {"A", "B", "C"}
VALID_REGIONS = {"华东", "华南", "华北", "西南"}
VALID_VISIT_TYPES = {"拜访", "电话", "会议"}
DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d")

EXPECTED_FIELDS = {
    "hcp.csv": ["hcp_id", "hcp_name", "hospital", "specialty", "tier"],
    "rep.csv": ["rep_id", "rep_name", "region", "hire_date"],
    "visit.csv": [
        "visit_id",
        "rep_id",
        "hcp_id",
        "visit_date",
        "visit_type",
        "duration_min",
    ],
}


def text(value: str | None) -> str:
    """去掉首尾空格；空值统一成空字符串。"""
    return (value or "").strip()


def parse_date(value: str) -> tuple[str | None, str | None]:
    """把多种日期写法统一成 ISO 格式；失败时返回原因。"""
    value = text(value)
    if not value:
        return None, "日期为空"
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(value, date_format).date().isoformat(), None
        except ValueError:
            continue
    return None, f"日期格式错误: {value}"


def read_dict_rows(path: Path, expected_fields: list[str]) -> list[tuple[int, dict[str, str]]]:
    """读取带表头的 CSV；表头不对时直接失败。"""
    if not path.exists():
        raise MigrationError(f"找不到源文件: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != expected_fields:
            raise MigrationError(
                f"{path.name} 表头不正确，期望 {expected_fields}，实际 {reader.fieldnames}"
            )
        rows: list[tuple[int, dict[str, str]]] = []
        for line_number, row in enumerate(reader, start=2):
            # DictReader 把多余的列放在 None 键下，这里视为文件结构错误。
            if None in row:
                raise MigrationError(f"{path.name} 第 {line_number} 行列数过多")
            rows.append((line_number, row))
        return rows


def _reject(
    rejected: list[tuple[str, int, str, str, str, dict[str, str]]],
    *,
    source_file: str,
    line_number: int,
    record_id: str,
    rule_id: str,
    reason: str,
    raw_row: dict[str, str],
) -> None:
    rejected.append(
        (source_file, line_number, record_id, rule_id, reason, raw_row)
    )


def migrate_visits(
    conn: sqlite3.Connection,
    raw_dir: Path = db.RAW_DIR,
) -> RunResult:
    """迁移拜访数据；每次重跑都会替换三张目标表。"""
    config = dataset_config("visits")
    hcp_rows = read_dict_rows(raw_dir / "hcp.csv", EXPECTED_FIELDS["hcp.csv"])
    rep_rows = read_dict_rows(raw_dir / "rep.csv", EXPECTED_FIELDS["rep.csv"])
    visit_rows = read_dict_rows(raw_dir / "visit.csv", EXPECTED_FIELDS["visit.csv"])

    rejected: list[tuple[str, int, str, str, str, dict[str, str]]] = []
    raw_rows = len(hcp_rows) + len(rep_rows) + len(visit_rows)
    accepted = 0
    rejected_count = 0

    started = time.perf_counter()
    with db.transaction(conn):
        # 拜访表有外键，先删子表。
        conn.execute("DELETE FROM visit")
        conn.execute("DELETE FROM hcp")
        conn.execute("DELETE FROM rep")

        run_id = start_run(conn, "visits", config["source_files"])

        loaded_hcp_ids: set[str] = set()
        loaded_rep_ids: set[str] = set()
        seen_visit_ids: set[str] = set()

        # 1. 医生
        for line_number, row in hcp_rows:
            hcp_id = text(row.get("hcp_id")).upper()
            hcp_name = text(row.get("hcp_name"))
            hospital = text(row.get("hospital"))
            specialty = text(row.get("specialty"))
            tier = text(row.get("tier")).upper()

            rule_id: str | None = None
            reason = ""
            if not hcp_id:
                rule_id, reason = "VR-01", "必填字段缺失: hcp_id"
            elif not hcp_name:
                rule_id, reason = "VR-01", "必填字段缺失: hcp_name"
            elif not hospital:
                rule_id, reason = "VR-01", "必填字段缺失: hospital"
            elif not specialty:
                rule_id, reason = "VR-01", "必填字段缺失: specialty"
            elif not tier:
                rule_id, reason = "VR-01", "必填字段缺失: tier"
            elif hcp_id in loaded_hcp_ids:
                rule_id, reason = "VR-02", "重复ID: hcp_id"
            elif tier not in VALID_TIERS:
                rule_id, reason = "VR-06", f"值域错误: tier={tier}"

            if rule_id is None:
                try:
                    conn.execute(
                        "INSERT INTO hcp (hcp_id, hcp_name, hospital, specialty, tier) VALUES (?, ?, ?, ?, ?)",
                        (hcp_id, hcp_name, hospital, specialty, tier),
                    )
                except sqlite3.IntegrityError as error:
                    rule_id, reason = "VR-08", f"数据库约束失败: {error}"
                else:
                    loaded_hcp_ids.add(hcp_id)
                    accepted += 1

            if rule_id is not None:
                _reject(
                    rejected,
                    source_file="hcp.csv",
                    line_number=line_number,
                    record_id=hcp_id,
                    rule_id=rule_id,
                    reason=reason,
                    raw_row=row,
                )
                rejected_count += 1

        # 2. 代表
        for line_number, row in rep_rows:
            rep_id = text(row.get("rep_id")).upper()
            rep_name = text(row.get("rep_name"))
            region = text(row.get("region"))
            hire_date, date_error = parse_date(text(row.get("hire_date")))

            rule_id = None
            reason = ""
            if not rep_id:
                rule_id, reason = "VR-01", "必填字段缺失: rep_id"
            elif not rep_name:
                rule_id, reason = "VR-01", "必填字段缺失: rep_name"
            elif not region:
                rule_id, reason = "VR-01", "必填字段缺失: region"
            elif rep_id in loaded_rep_ids:
                rule_id, reason = "VR-02", "重复ID: rep_id"
            elif region not in VALID_REGIONS:
                rule_id, reason = "VR-06", f"值域错误: region={region}"
            elif date_error is not None:
                rule_id, reason = "VR-04", f"入职日期错误: {date_error}"

            if rule_id is None:
                try:
                    conn.execute(
                        "INSERT INTO rep (rep_id, rep_name, region, hire_date) VALUES (?, ?, ?, ?)",
                        (rep_id, rep_name, region, hire_date),
                    )
                except sqlite3.IntegrityError as error:
                    rule_id, reason = "VR-08", f"数据库约束失败: {error}"
                else:
                    loaded_rep_ids.add(rep_id)
                    accepted += 1

            if rule_id is not None:
                _reject(
                    rejected,
                    source_file="rep.csv",
                    line_number=line_number,
                    record_id=rep_id,
                    rule_id=rule_id,
                    reason=reason,
                    raw_row=row,
                )
                rejected_count += 1

        # 3. 拜访
        for line_number, row in visit_rows:
            visit_id = text(row.get("visit_id")).upper()
            rep_id = text(row.get("rep_id")).upper()
            hcp_id = text(row.get("hcp_id")).upper()
            visit_type = text(row.get("visit_type"))
            duration_text = text(row.get("duration_min"))
            visit_date, date_error = parse_date(text(row.get("visit_date")))
            duration_min: int | None = None

            rule_id = None
            reason = ""
            if not visit_id:
                rule_id, reason = "VR-01", "必填字段缺失: visit_id"
            elif not rep_id:
                rule_id, reason = "VR-01", "必填字段缺失: rep_id"
            elif not hcp_id:
                rule_id, reason = "VR-01", "必填字段缺失: hcp_id"
            elif not text(row.get("visit_date")):
                rule_id, reason = "VR-01", "必填字段缺失: visit_date"
            elif not visit_type:
                rule_id, reason = "VR-01", "必填字段缺失: visit_type"
            elif not duration_text:
                rule_id, reason = "VR-01", "必填字段缺失: duration_min"
            elif visit_id in seen_visit_ids:
                rule_id, reason = "VR-02", "重复ID: visit_id"
            elif rep_id not in loaded_rep_ids:
                rule_id, reason = "VR-03", f"外键不存在: rep_id={rep_id}"
            elif hcp_id not in loaded_hcp_ids:
                rule_id, reason = "VR-03", f"外键不存在: hcp_id={hcp_id}"
            elif date_error is not None:
                rule_id, reason = "VR-04", f"拜访日期错误: {date_error}"
            elif not ("2026-01-01" <= visit_date <= "2026-12-31"):
                rule_id, reason = "VR-05", f"拜访日期超出业务范围: {visit_date}"
            elif visit_type not in VALID_VISIT_TYPES:
                rule_id, reason = "VR-06", f"值域错误: visit_type={visit_type}"
            else:
                try:
                    duration_min = int(duration_text)
                except ValueError:
                    rule_id, reason = "VR-07", f"duration_min 非整数: {duration_text}"
                else:
                    if duration_min < 5 or duration_min > 240:
                        rule_id, reason = (
                            "VR-07",
                            f"duration_min 超出范围: {duration_min}",
                        )

            if rule_id is None and duration_min is not None:
                try:
                    conn.execute(
                        """
                        INSERT INTO visit
                            (visit_id, rep_id, hcp_id, visit_date, visit_type, duration_min)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (visit_id, rep_id, hcp_id, visit_date, visit_type, duration_min),
                    )
                except sqlite3.IntegrityError as error:
                    rule_id, reason = "VR-08", f"数据库约束失败: {error}"
                else:
                    seen_visit_ids.add(visit_id)
                    accepted += 1

            if rule_id is not None:
                _reject(
                    rejected,
                    source_file="visit.csv",
                    line_number=line_number,
                    record_id=visit_id,
                    rule_id=rule_id,
                    reason=reason,
                    raw_row=row,
                )
                rejected_count += 1

        for source_file, line_number, record_id, rule_id, reason, raw_row in rejected:
            log_rejection(
                conn,
                run_id=run_id,
                dataset="visits",
                source_file=source_file,
                line_number=line_number,
                record_id=record_id,
                rule_id=rule_id,
                reason=reason,
                raw_row=raw_row,
            )

        duration_ms = int((time.perf_counter() - started) * 1000)
        finish_run(
            conn,
            run_id,
            raw_rows=raw_rows,
            accepted_rows=accepted,
            rejected_rows=rejected_count,
            duration_ms=duration_ms,
        )

    return RunResult(
        dataset="visits",
        run_id=run_id,
        raw_rows=raw_rows,
        accepted_rows=accepted,
        rejected_rows=rejected_count,
        duration_ms=duration_ms,
        table_counts=db.table_counts(conn),
    )
