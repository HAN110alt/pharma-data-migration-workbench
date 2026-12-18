"""生成总览工作簿和拒绝日志 CSV。"""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import db, reconcile
from .rules import dataset_config, rule_label, rules_for

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_WORKBOOK = BASE_DIR / "deliverables" / "实施总览.xlsx"
DEFAULT_LOG_CSV = BASE_DIR / "data" / "migration_log.csv"

TITLE_FONT = Font(name="Microsoft YaHei", size=16, bold=True, color="14354D")
SUB_FONT = Font(name="Microsoft YaHei", size=9, color="5C6B73")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1F2D33")
HEADER_FILL = PatternFill("solid", fgColor="1F4E5F")
ACCENT_FILL = PatternFill("solid", fgColor="DDF3EF")
PASS_FILL = PatternFill("solid", fgColor="D9F2D9")
FAIL_FILL = PatternFill("solid", fgColor="F8D7DA")
THIN = Side(style="thin", color="C9D6DB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

TRAINING_REMEDY = {
    "TR-01": "补员工编号，按名册核实后再导入",
    "TR-02": "核对名册版本，确认工号是否录错",
    "TR-03": "查原通知，确认正确截止日",
    "TR-04": "确认是否完成，补 Y/N",
    "TR-05": "确认保留首条，隔离重复行",
    "TR-06": "比对签到表或完成记录，确认正确版本",
}

VISIT_REMEDY = {
    "VR-01": "补齐必填字段",
    "VR-02": "确认保留哪一条记录",
    "VR-03": "先修父表，或补建医生/代表",
    "VR-04": "确认正确日期",
    "VR-05": "确认拜访日期是否录错年份",
    "VR-06": "核对允许值",
    "VR-07": "确认拜访时长",
    "VR-08": "检查数据库约束与重复数据",
}


def _local_time(value: str | None) -> str:
    """把 UTC 时间转成本机时区，方便阅读。"""
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return value


def _title(ws, text: str, last_col: int) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_col)
    cell = ws.cell(1, 1, text)
    cell.font = TITLE_FONT
    cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 28


def _note(ws, row: int, text: str, last_col: int) -> None:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_col)
    cell = ws.cell(row, 1, text)
    cell.font = SUB_FONT
    cell.alignment = Alignment(vertical="center")


def _table(
    ws,
    top_row: int,
    headers: list[str],
    rows: list[list[Any]],
    widths: list[int],
    *,
    freeze: bool = False,
    wrap: bool = True,
) -> int:
    """写一个带表头的表格，返回下一个可用行号。"""
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(top_row, col, header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[top_row].height = 24

    for offset, row in enumerate(rows, start=1):
        for col, value in enumerate(row, start=1):
            cell = ws.cell(top_row + offset, col, value)
            cell.font = BODY_FONT
            cell.alignment = Alignment(vertical="top", wrap_text=wrap)
            cell.border = BORDER

    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width

    if freeze:
        ws.freeze_panes = ws.cell(top_row + 1, 1)
    return top_row + len(rows) + 2


def _style_sheet(ws) -> None:
    ws.sheet_view.showGridLines = False


def _raw_training_row(item: dict[str, Any]) -> list[str]:
    raw = item.get("raw")
    if isinstance(raw, list):
        return [str(value) for value in raw]
    return [""] * 5


def build_summary_workbook(
    conn: sqlite3.Connection, out_path: Path | str | None = None
) -> Path:
    """生成 deliverables/实施总览.xlsx。"""
    out_path = Path(out_path) if out_path else DEFAULT_WORKBOOK
    out_path.parent.mkdir(parents=True, exist_ok=True)

    overview = reconcile.overview(conn)
    training_run = overview["training"]["run"]
    visits_run = overview["visits"]["run"]
    training_status = overview["training"]["status"]
    tables = overview["integrity"]["tables"]

    wb = Workbook()

    # 1. 总览
    ws = wb.active
    ws.title = "总览"
    _style_sheet(ws)
    _title(ws, "药企数据迁移实施总览", 7)
    _note(
        ws,
        2,
        "数据全部为合成数据；本表由迁移结果自动生成。统计日："
        + overview["reference_date"],
        7,
    )

    training_targets = f"employee={tables['employee']}，training_record={tables['training_record']}"
    visits_targets = f"hcp={tables['hcp']}，rep={tables['rep']}，visit={tables['visit']}"
    rows: list[list[Any]] = []
    for title, run, targets in (
        ("培训台账", training_run, training_targets),
        ("医药代表拜访", visits_run, visits_targets),
    ):
        if run:
            raw = run["raw_rows"]
            accepted = run["accepted_rows"]
            rejected = run["rejected_rows"]
            rate = accepted / raw if raw else 0
            rows.append(
                [
                    title,
                    " + ".join(run["source_files"]),
                    raw,
                    accepted,
                    rejected,
                    round(rate, 4),
                    targets,
                ]
            )
        else:
            rows.append([title, "尚未迁移", "", "", "", "", targets])

    next_row = _table(
        ws,
        4,
        ["数据集", "源文件", "原始记录", "接收", "拒绝", "接收率", "目标表行数"],
        rows,
        [18, 36, 12, 12, 12, 12, 42],
        freeze=True,
    )

    _note(ws, next_row, "关键检查", 7)
    diff_training = (
        training_run["raw_rows"] - training_run["accepted_rows"] - training_run["rejected_rows"]
        if training_run
        else ""
    )
    diff_visits = (
        visits_run["raw_rows"] - visits_run["accepted_rows"] - visits_run["rejected_rows"]
        if visits_run
        else ""
    )
    check_top = next_row + 1
    next_row = _table(
        ws,
        check_top,
        ["检查项", "实际值", "期望值", "结果"],
        [
            ["培训对账差额", diff_training, 0, "通过" if diff_training == 0 else "不通过"],
            ["拜访对账差额", diff_visits, 0, "通过" if diff_visits == 0 else "不通过"],
            [
                "外键违规",
                overview["integrity"]["foreign_key_violations"],
                0,
                "通过" if overview["integrity"]["foreign_key_violations"] == 0 else "不通过",
            ],
        ],
        [18, 14, 14, 12],
    )
    for row in range(check_top + 1, check_top + 4):
        result_cell = ws.cell(row, 4)
        result_cell.fill = PASS_FILL if result_cell.value == "通过" else FAIL_FILL

    # 2. 培训看板
    ws = wb.create_sheet("培训看板")
    _style_sheet(ws)
    _title(ws, "培训台账看板", 5)
    _note(ws, 2, f"统计日：{overview['reference_date']}；状态按统计日实时计算。", 5)
    next_row = _table(
        ws,
        4,
        ["培训任务", "数量"],
        [
            ["已完成", training_status["completed"]],
            ["逾期", training_status["overdue"]],
            ["待完成", training_status["pending"]],
            ["合计", training_status["completed"] + training_status["overdue"] + training_status["pending"]],
        ],
        [24, 14],
    )
    dept_rows = [
        [item["department"], item["completed"], item["overdue"], item["pending"], item["total"]]
        for item in overview["training"]["departments"]
    ]
    next_row = _table(
        ws,
        next_row,
        ["部门", "已完成", "逾期", "待完成", "合计"],
        dept_rows,
        [24, 14, 14, 14, 14],
    )
    exception_rows = [
        [item["rule_id"], item["label"], item["count"]]
        for item in overview["training"]["rule_counts"]
    ]
    _table(
        ws,
        next_row,
        ["规则编号", "原因", "条数"],
        exception_rows,
        [24, 24, 14],
    )

    # 3. 培训异常
    ws = wb.create_sheet("培训异常")
    _style_sheet(ws)
    _title(ws, "培训台账隔离记录", 9)
    _note(ws, 2, "每一行保留源文件行号和原始字段；处理建议需由培训管理员确认后再改数据。", 9)
    items, _ = reconcile.query_exceptions(conn, "training", page=1, page_size=1000)
    rows = []
    for item in items:
        raw = _raw_training_row(item)
        rows.append(
            [
                item["line_number"],
                raw[0],
                raw[1],
                raw[2],
                raw[3],
                raw[4],
                item["rule_id"],
                item["reason"],
                TRAINING_REMEDY.get(item["rule_id"], ""),
            ]
        )
    _table(
        ws,
        4,
        ["源行", "原工号", "课程", "版本", "截止日", "完成标记", "规则编号", "原因", "处理建议"],
        rows,
        [10, 14, 14, 10, 14, 12, 12, 14, 42],
        freeze=True,
    )

    # 4. 拜访看板
    ws = wb.create_sheet("拜访看板")
    _style_sheet(ws)
    _title(ws, "医药代表拜访看板", 5)
    _note(ws, 2, "只统计成功入库的拜访；拒绝记录见“拜访异常”页。", 5)
    next_row = _table(
        ws,
        4,
        ["指标", "数量"],
        [
            ["医生", tables["hcp"]],
            ["代表", tables["rep"]],
            ["拜访", tables["visit"]],
            ["原始记录", visits_run["raw_rows"] if visits_run else ""],
            ["拒绝记录", visits_run["rejected_rows"] if visits_run else ""],
        ],
        [24, 14],
    )
    next_row = _table(
        ws,
        next_row,
        ["月份", "拜访次数"],
        [[item["month"], item["count"]] for item in overview["visits"]["by_month"]],
        [24, 16],
    )
    next_row = _table(
        ws,
        next_row,
        ["医生分级", "医生数", "拜访次数"],
        [
            [item["tier"], item["hcp_count"], item["count"]]
            for item in overview["visits"]["by_tier"]
        ],
        [24, 16, 16],
    )
    next_row = _table(
        ws,
        next_row,
        ["区域", "代表数", "拜访次数"],
        [
            [item["region"], item["rep_count"], item["count"]]
            for item in overview["visits"]["by_region"]
        ],
        [24, 16, 16],
    )
    _table(
        ws,
        next_row,
        ["规则编号", "原因", "条数"],
        [
            [item["rule_id"], item["label"], item["count"]]
            for item in overview["visits"]["rule_counts"]
        ],
        [24, 24, 14],
    )

    # 5. 拜访异常
    ws = wb.create_sheet("拜访异常")
    _style_sheet(ws)
    _title(ws, "拜访数据拒绝记录", 8)
    _note(ws, 2, "按源文件、原始行号、规则编号追溯；raw 列保留原始字段。", 8)
    items, _ = reconcile.query_exceptions(conn, "visits", page=1, page_size=1000)
    rows = []
    for item in items:
        rows.append(
            [
                item["source_file"],
                item["line_number"],
                item["record_id"],
                item["rule_id"],
                item["rule_label"],
                item["reason"],
                VISIT_REMEDY.get(item["rule_id"], ""),
                str(item.get("raw", "")),
            ]
        )
    _table(
        ws,
        4,
        ["源文件", "行号", "记录 ID", "规则编号", "规则", "原因", "处理建议", "原始字段"],
        rows,
        [14, 10, 14, 12, 22, 34, 28, 50],
        freeze=True,
    )

    # 6. 验收用例
    ws = wb.create_sheet("验收用例")
    _style_sheet(ws)
    _title(ws, "迁移验收用例", 5)
    _note(ws, 2, "以下为自动检查结果；人工验收仍应按交付文档逐项操作并留痕。", 5)
    checks = reconcile.uat_checks(conn)
    next_row = _table(
        ws,
        4,
        ["编号", "检查项", "预期", "实际", "结果"],
        [
            [item["id"], item["name"], item["expected"], item["actual"], "通过" if item["passed"] else "失败"]
            for item in checks
        ],
        [12, 32, 16, 16, 10],
        freeze=True,
    )
    for row in range(5, 5 + len(checks)):
        result_cell = ws.cell(row, 5)
        result_cell.fill = PASS_FILL if result_cell.value == "通过" else FAIL_FILL

    # 7. 规则说明
    ws = wb.create_sheet("规则说明")
    _style_sheet(ws)
    _title(ws, "迁移规则编号", 4)
    rule_rows = []
    for dataset in db.DATASETS:
        title = dataset_config(dataset)["title"]
        for rule_id, meta in rules_for(dataset).items():
            rule_rows.append([title, rule_id, meta["label"], meta["description"]])
    _table(
        ws,
        4,
        ["数据集", "规则编号", "名称", "说明"],
        rule_rows,
        [26, 12, 24, 56],
        freeze=True,
    )

    # 8. 运行记录
    ws = wb.create_sheet("运行记录")
    _style_sheet(ws)
    _title(ws, "迁移运行记录", 9)
    _note(ws, 2, "每次迁移都会追加一条记录；目标表以最近一次运行为准。", 9)
    history = reconcile.run_history(conn, 50)
    _table(
        ws,
        4,
        ["运行 ID", "数据集", "开始时间", "原始", "接收", "拒绝", "耗时(ms)", "统计日", "源文件"],
        [
            [
                item["run_id"],
                item["dataset"],
                _local_time(item["started_at"]),
                item["raw_rows"],
                item["accepted_rows"],
                item["rejected_rows"],
                item["duration_ms"],
                item["reference_date"] or "",
                " + ".join(item["source_files"]),
            ]
            for item in history
        ],
        [10, 12, 20, 10, 10, 10, 12, 14, 40],
        freeze=True,
    )

    wb.save(out_path)
    return out_path


def export_log_csv(
    conn: sqlite3.Connection, out_path: Path | str | None = None
) -> Path:
    """导出两个数据集最近一次运行的拒绝明细。"""
    out_path = Path(out_path) if out_path else DEFAULT_LOG_CSV
    out_path.parent.mkdir(parents=True, exist_ok=True)

    rows: list[list[Any]] = []
    for dataset in db.DATASETS:
        items, _ = reconcile.query_exceptions(conn, dataset, page=1, page_size=100000)
        for item in items:
            rows.append(
                [
                    dataset,
                    item["source_file"],
                    item["line_number"],
                    item["record_id"],
                    item["rule_id"],
                    item["rule_label"],
                    item["reason"],
                    item["raw_row"],
                ]
            )

    with out_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["数据集", "源文件", "原始行号", "记录ID", "规则编号", "规则", "原因", "原始内容"]
        )
        writer.writerows(rows)
    return out_path
