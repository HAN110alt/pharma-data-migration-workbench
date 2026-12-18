"""培训台账迁移：员工名册 + 培训记录。

规则顺序与原培训项目保持一致：
缺编号 -> 名册外 -> 日期无效 -> 标记无效 -> 重复 -> 冲突。
这样迁移出来的 940/60 可以和旧版交付物逐条对上。
"""

from __future__ import annotations

import csv
import time
from datetime import date
from pathlib import Path

import sqlite3

from . import db
from .db import RunResult, log_rejection, start_run, finish_run
from .errors import MigrationError
from .rules import dataset_config, default_reference_date, rule_label

EXPECTED_ROSTER_HEADER = ["员工编号", "部门"]
EXPECTED_TRAINING_HEADER = ["员工编号", "课程", "版本", "截止日", "完成标记"]


def read_csv_rows(path: Path, expected_header: list[str]) -> list[tuple[int, list[str]]]:
    """读取 CSV，返回 (原始行号, 字段列表)。

    表头对不上或列数不对时直接失败，避免把结构问题当成数据问题。
    """
    if not path.exists():
        raise MigrationError(f"找不到源文件: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        try:
            header = next(reader)
        except StopIteration as error:
            raise MigrationError(f"源文件为空: {path}") from error

        if [cell.strip() for cell in header] != expected_header:
            raise MigrationError(
                f"{path.name} 表头不正确，期望 {expected_header}，实际 {header}"
            )

        rows: list[tuple[int, list[str]]] = []
        for line_number, row in enumerate(reader, start=2):
            if len(row) != len(expected_header):
                raise MigrationError(
                    f"{path.name} 第 {line_number} 行列数不正确，期望 {len(expected_header)} 列，实际 {len(row)} 列"
                )
            rows.append((line_number, row))
        return rows


def _is_iso_date(value: str) -> bool:
    """只接受 YYYY-MM-DD 这种可解析的日期。"""
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def migrate_training(
    conn: sqlite3.Connection,
    raw_dir: Path = db.RAW_DIR,
    reference_date: str | None = None,
) -> RunResult:
    """迁移培训台账；每次重跑都会替换目标表，但保留历史运行记录。"""
    config = dataset_config("training")
    reference_date = reference_date or default_reference_date()

    roster_rows = read_csv_rows(raw_dir / "员工名册.csv", EXPECTED_ROSTER_HEADER)
    training_rows = read_csv_rows(raw_dir / "培训记录.csv", EXPECTED_TRAINING_HEADER)

    employees: dict[str, str] = {}
    for line_number, row in roster_rows:
        employee_id = row[0].strip().upper()
        department = row[1].strip()
        if not employee_id or not department:
            raise MigrationError(f"员工名册.csv 第 {line_number} 行存在空字段")
        if employee_id in employees:
            raise MigrationError(
                f"员工名册.csv 第 {line_number} 行员工编号重复: {employee_id}"
            )
        employees[employee_id] = department

    accepted: list[tuple[str, str, str, str, str, int]] = []
    rejected: list[tuple[int, str, str, str, list[str]]] = []
    seen: dict[tuple[str, str, str], tuple[str, str]] = {}

    for line_number, row in training_rows:
        raw_employee_id, course, version, due_date, completed = row
        employee_id = raw_employee_id.strip().upper()
        key = (employee_id, course, version)

        rule_id: str | None = None
        if not employee_id:
            rule_id = "TR-01"
        elif employee_id not in employees:
            rule_id = "TR-02"
        elif not _is_iso_date(due_date):
            rule_id = "TR-03"
        elif completed not in ("Y", "N"):
            rule_id = "TR-04"
        elif key in seen and seen[key] == (due_date, completed):
            rule_id = "TR-05"
        elif key in seen:
            rule_id = "TR-06"

        if rule_id is not None:
            rejected.append(
                (line_number, employee_id, rule_id, rule_label("training", rule_id), row)
            )
            continue

        seen[key] = (due_date, completed)
        accepted.append((employee_id, course, version, due_date, completed, line_number))

    started = time.perf_counter()
    with db.transaction(conn):
        # 先删子表再删父表，避免外键报错。
        conn.execute("DELETE FROM training_record")
        conn.execute("DELETE FROM employee")

        run_id = start_run(
            conn,
            "training",
            config["source_files"],
            reference_date=reference_date,
        )

        conn.executemany(
            "INSERT INTO employee (employee_id, department) VALUES (?, ?)",
            sorted(employees.items()),
        )
        conn.executemany(
            """
            INSERT INTO training_record
                (employee_id, course, version, due_date, completed, source_line)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            accepted,
        )

        for line_number, employee_id, rule_id, reason, raw_row in rejected:
            log_rejection(
                conn,
                run_id=run_id,
                dataset="training",
                source_file="培训记录.csv",
                line_number=line_number,
                record_id=employee_id,
                rule_id=rule_id,
                reason=reason,
                raw_row=raw_row,
            )

        duration_ms = int((time.perf_counter() - started) * 1000)
        finish_run(
            conn,
            run_id,
            raw_rows=len(training_rows),
            accepted_rows=len(accepted),
            rejected_rows=len(rejected),
            duration_ms=duration_ms,
        )

    return RunResult(
        dataset="training",
        run_id=run_id,
        raw_rows=len(training_rows),
        accepted_rows=len(accepted),
        rejected_rows=len(rejected),
        duration_ms=duration_ms,
        table_counts=db.table_counts(conn),
    )
