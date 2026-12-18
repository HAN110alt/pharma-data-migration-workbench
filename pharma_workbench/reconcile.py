"""对账、汇总查询和验收检查。

看板、报表和测试都从这里取数字，避免每个地方各算一遍。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import db
from .rules import dataset_config, default_reference_date, rule_label, rules_for


def _run_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """把 migration_run 行转成前端好用的字典。"""
    if row is None:
        return None
    result = dict(row)
    try:
        result["source_files"] = json.loads(result.get("source_files") or "[]")
    except json.JSONDecodeError:
        result["source_files"] = []
    return result


def _page(page: int, page_size: int, max_page_size: int = 1000) -> tuple[int, int, int]:
    """统一分页参数，避免前端传入负数或过大的 page_size。"""
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), max_page_size))
    offset = (page - 1) * page_size
    return page, page_size, offset


def latest_runs(conn: sqlite3.Connection) -> dict[str, dict[str, Any] | None]:
    """两个数据集最近一次运行。"""
    return {
        dataset: _run_dict(db.latest_run(conn, dataset))
        for dataset in db.DATASETS
    }


def run_history(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    """运行历史，供看板的“运行记录”页使用。"""
    return [_run_dict(row) or {} for row in db.run_history(conn, limit)]


def training_reference_date(conn: sqlite3.Connection) -> str:
    """优先使用最近一次培训迁移的统计日；没有运行记录时用配置默认值。"""
    run = db.latest_run(conn, "training")
    if run is not None and run["reference_date"]:
        return str(run["reference_date"])
    return default_reference_date()


def training_status_counts(
    conn: sqlite3.Connection, reference_date: str | None = None
) -> dict[str, int]:
    """按统计日计算已完成、逾期、待完成。"""
    reference_date = reference_date or training_reference_date(conn)
    row = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN completed = 'Y' THEN 1 ELSE 0 END), 0) AS completed,
            COALESCE(SUM(CASE WHEN completed = 'N' AND due_date < ? THEN 1 ELSE 0 END), 0) AS overdue,
            COALESCE(SUM(CASE WHEN completed = 'N' AND due_date >= ? THEN 1 ELSE 0 END), 0) AS pending
        FROM training_record
        """,
        (reference_date, reference_date),
    ).fetchone()
    return {
        "completed": int(row["completed"]),
        "overdue": int(row["overdue"]),
        "pending": int(row["pending"]),
    }


def training_department_counts(
    conn: sqlite3.Connection, reference_date: str | None = None
) -> list[dict[str, Any]]:
    """按部门汇总培训任务状态。"""
    reference_date = reference_date or training_reference_date(conn)
    rows = conn.execute(
        """
        SELECT
            e.department,
            COALESCE(SUM(CASE WHEN t.completed = 'Y' THEN 1 ELSE 0 END), 0) AS completed,
            COALESCE(SUM(CASE WHEN t.completed = 'N' AND t.due_date < ? THEN 1 ELSE 0 END), 0) AS overdue,
            COALESCE(SUM(CASE WHEN t.completed = 'N' AND t.due_date >= ? THEN 1 ELSE 0 END), 0) AS pending
        FROM training_record t
        JOIN employee e ON e.employee_id = t.employee_id
        GROUP BY e.department
        ORDER BY e.department
        """,
        (reference_date, reference_date),
    ).fetchall()
    return [
        {
            "department": row["department"],
            "completed": int(row["completed"]),
            "overdue": int(row["overdue"]),
            "pending": int(row["pending"]),
            "total": int(row["completed"]) + int(row["overdue"]) + int(row["pending"]),
        }
        for row in rows
    ]


def _rule_counts(conn: sqlite3.Connection, dataset: str, run_id: int | None) -> list[dict[str, Any]]:
    """某个数据集最近一次运行的拒绝原因分布。"""
    if run_id is None:
        return []
    rows = conn.execute(
        """
        SELECT rule_id, COUNT(*) AS count
        FROM migration_log
        WHERE dataset = ? AND run_id = ?
        GROUP BY rule_id
        ORDER BY rule_id
        """,
        (dataset, run_id),
    ).fetchall()
    return [
        {
            "rule_id": row["rule_id"],
            "label": rule_label(dataset, row["rule_id"]),
            "count": int(row["count"]),
        }
        for row in rows
    ]


def query_exceptions(
    conn: sqlite3.Connection,
    dataset: str,
    *,
    rule_id: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    """查询某个数据集最近一次运行的拒绝明细。"""
    run = db.latest_run(conn, dataset)
    if run is None:
        return [], 0

    page, page_size, offset = _page(page, page_size)
    where = ["dataset = ?", "run_id = ?"]
    params: list[Any] = [dataset, run["run_id"]]
    if rule_id:
        where.append("rule_id = ?")
        params.append(rule_id)
    if q:
        where.append(
            "(instr(lower(reason), lower(?)) > 0 OR instr(lower(source_file), lower(?)) > 0 "
            "OR instr(lower(record_id), lower(?)) > 0 OR instr(lower(raw_row), lower(?)) > 0)"
        )
        params.extend([q, q, q, q])

    where_sql = " AND ".join(where)
    total = int(
        conn.execute(
            f"SELECT COUNT(*) FROM migration_log WHERE {where_sql}", params
        ).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT id, source_file, line_number, record_id, rule_id, reason, raw_row
        FROM migration_log
        WHERE {where_sql}
        ORDER BY line_number, id
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, offset],
    ).fetchall()

    items: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        try:
            item["raw"] = json.loads(item["raw_row"])
        except json.JSONDecodeError:
            item["raw"] = item["raw_row"]
        item["rule_label"] = rule_label(dataset, item["rule_id"])
        items.append(item)
    return items, total


def query_training_records(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    department: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    """查询已入库的培训任务，状态按统计日实时计算。"""
    reference_date = training_reference_date(conn)
    page, page_size, offset = _page(page, page_size)

    where = ["1 = 1"]
    params: list[Any] = [reference_date]
    if status:
        where.append("status = ?")
        params.append(status)
    if department:
        where.append("department = ?")
        params.append(department)
    if q:
        where.append(
            "(instr(lower(employee_id), lower(?)) > 0 "
            "OR instr(lower(course), lower(?)) > 0)"
        )
        params.extend([q, q])

    where_sql = " AND ".join(where)
    cte = """
        WITH tasks AS (
            SELECT
                t.record_id, t.employee_id, e.department, t.course, t.version,
                t.due_date, t.completed,
                CASE
                    WHEN t.completed = 'Y' THEN '已完成'
                    WHEN t.due_date < ? THEN '逾期'
                    ELSE '待完成'
                END AS status
            FROM training_record t
            JOIN employee e ON e.employee_id = t.employee_id
        )
    """
    total = int(
        conn.execute(
            f"{cte} SELECT COUNT(*) FROM tasks WHERE {where_sql}", params
        ).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        {cte}
        SELECT * FROM tasks
        WHERE {where_sql}
        ORDER BY record_id
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, offset],
    ).fetchall()
    return [dict(row) for row in rows], total


def query_visits(
    conn: sqlite3.Connection,
    *,
    region: str | None = None,
    tier: str | None = None,
    month: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    """查询拜访明细，按时间倒序。"""
    page, page_size, offset = _page(page, page_size)
    where = ["1 = 1"]
    params: list[Any] = []
    if region:
        where.append("r.region = ?")
        params.append(region)
    if tier:
        where.append("h.tier = ?")
        params.append(tier)
    if month:
        where.append("substr(v.visit_date, 1, 7) = ?")
        params.append(month)
    if q:
        where.append(
            "(instr(lower(v.visit_id), lower(?)) > 0 "
            "OR instr(lower(h.hcp_name), lower(?)) > 0 "
            "OR instr(lower(r.rep_name), lower(?)) > 0)"
        )
        params.extend([q, q, q])

    where_sql = " AND ".join(where)
    base = """
        FROM visit v
        JOIN hcp h ON h.hcp_id = v.hcp_id
        JOIN rep r ON r.rep_id = v.rep_id
    """
    total = int(
        conn.execute(
            f"SELECT COUNT(*) {base} WHERE {where_sql}", params
        ).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT
            v.visit_id, v.visit_date, v.visit_type, v.duration_min,
            h.hcp_id, h.hcp_name, h.hospital, h.tier,
            r.rep_id, r.rep_name, r.region
        {base}
        WHERE {where_sql}
        ORDER BY v.visit_date DESC, v.visit_id DESC
        LIMIT ? OFFSET ?
        """,
        [*params, page_size, offset],
    ).fetchall()
    return [dict(row) for row in rows], total


def visit_by_month(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT substr(visit_date, 1, 7) AS month, COUNT(*) AS count
        FROM visit
        GROUP BY month
        ORDER BY month
        """
    ).fetchall()
    return [{"month": row["month"], "count": int(row["count"])} for row in rows]


def visit_by_tier(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT h.tier, COUNT(DISTINCT h.hcp_id) AS hcp_count, COUNT(*) AS count
        FROM visit v
        JOIN hcp h ON h.hcp_id = v.hcp_id
        GROUP BY h.tier
        ORDER BY h.tier
        """
    ).fetchall()
    return [
        {
            "tier": row["tier"],
            "hcp_count": int(row["hcp_count"]),
            "count": int(row["count"]),
        }
        for row in rows
    ]


def visit_by_region(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT r.region, COUNT(DISTINCT r.rep_id) AS rep_count, COUNT(*) AS count
        FROM visit v
        JOIN rep r ON r.rep_id = v.rep_id
        GROUP BY r.region
        ORDER BY r.region
        """
    ).fetchall()
    return [
        {
            "region": row["region"],
            "rep_count": int(row["rep_count"]),
            "count": int(row["count"]),
        }
        for row in rows
    ]


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """给 Web 看板、静态演示和报表用的一份完整汇总。"""
    runs = latest_runs(conn)
    tables = db.table_counts(conn)
    fk_violations = db.foreign_key_violations(conn)
    reference_date = training_reference_date(conn)

    training_run = runs["training"]
    visits_run = runs["visits"]

    return {
        "generated_at": db.now_iso(),
        "reference_date": reference_date,
        "runs": runs,
        "integrity": {
            "foreign_key_violations": len(fk_violations),
            "tables": tables,
        },
        "training": {
            "run": training_run,
            "status": training_status_counts(conn, reference_date),
            "departments": training_department_counts(conn, reference_date),
            "rule_counts": _rule_counts(
                conn, "training", training_run["run_id"] if training_run else None
            ),
            "tables": {
                "employee": tables["employee"],
                "training_record": tables["training_record"],
            },
        },
        "visits": {
            "run": visits_run,
            "rule_counts": _rule_counts(
                conn, "visits", visits_run["run_id"] if visits_run else None
            ),
            "by_month": visit_by_month(conn),
            "by_tier": visit_by_tier(conn),
            "by_region": visit_by_region(conn),
            "tables": {
                "hcp": tables["hcp"],
                "rep": tables["rep"],
                "visit": tables["visit"],
            },
        },
    }


def uat_checks(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """把验收用例变成可重复执行的检查，写入总览工作簿。"""
    runs = latest_runs(conn)
    training_run = runs["training"]
    visits_run = runs["visits"]
    reference_date = training_reference_date(conn)
    status = training_status_counts(conn, reference_date)
    tables = db.table_counts(conn)
    fk_violations = db.foreign_key_violations(conn)

    training_raw = training_run["raw_rows"] if training_run else None
    training_accepted = training_run["accepted_rows"] if training_run else None
    training_rejected = training_run["rejected_rows"] if training_run else None
    visits_raw = visits_run["raw_rows"] if visits_run else None
    visits_accepted = visits_run["accepted_rows"] if visits_run else None
    visits_rejected = visits_run["rejected_rows"] if visits_run else None

    def check(
        check_id: str, name: str, expected: Any, actual: Any
    ) -> dict[str, Any]:
        return {
            "id": check_id,
            "name": name,
            "expected": expected,
            "actual": actual,
            "passed": expected == actual,
        }

    status_total = (
        status["completed"] + status["overdue"] + status["pending"]
        if training_run
        else None
    )
    training_diff = (
        training_raw - training_accepted - training_rejected
        if training_run
        else None
    )
    visits_diff = (
        visits_raw - visits_accepted - visits_rejected if visits_run else None
    )

    return [
        check("UAT-01", "培训原始记录", 1000, training_raw),
        check("UAT-02", "培训接收", 940, training_accepted),
        check("UAT-03", "培训隔离", 60, training_rejected),
        check("UAT-04", "培训对账差额", 0, training_diff),
        check("UAT-05", "培训已完成", 537, status["completed"]),
        check("UAT-06", "培训逾期", 202, status["overdue"]),
        check("UAT-07", "培训待完成", 201, status["pending"]),
        check("UAT-08", "培训状态合计", 940, status_total),
        check("UAT-09", "员工名册", 200, tables["employee"]),
        check("UAT-10", "拜访原始记录", 2225, visits_raw),
        check("UAT-11", "拜访入库", 2110, visits_accepted),
        check("UAT-12", "拜访拒绝", 115, visits_rejected),
        check("UAT-13", "拜访对账差额", 0, visits_diff),
        check("UAT-14", "医生表行数", 189, tables["hcp"]),
        check("UAT-15", "代表表行数", 21, tables["rep"]),
        check("UAT-16", "拜访表行数", 1900, tables["visit"]),
        check("UAT-17", "外键违规数", 0, len(fk_violations)),
    ]


def rule_catalog() -> dict[str, Any]:
    """规则配置的只读副本，给前端展示规则说明。"""
    return {
        dataset: {
            "title": dataset_config(dataset)["title"],
            "rules": rules_for(dataset),
        }
        for dataset in db.DATASETS
    }
