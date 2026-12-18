"""生成可直接双击打开的静态演示页。"""

from __future__ import annotations

import html
import sqlite3
from pathlib import Path

from . import reconcile

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DEMO = BASE_DIR / "demo" / "index.html"


def e(value: object) -> str:
    """HTML 转义，避免数据里的特殊字符破坏页面。"""
    return html.escape("" if value is None else str(value))


def table(headers: list[str], rows: list[list[object]], *, empty: str = "暂无数据") -> str:
    if not rows:
        return f'<p class="empty">{e(empty)}</p>'
    head = "".join(f"<th>{e(item)}</th>" for item in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{e(cell)}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def badge(text: str, kind: str = "normal") -> str:
    return f'<span class="badge {kind}">{e(text)}</span>'


def build_static_demo(
    conn: sqlite3.Connection, out_path: Path | str | None = None
) -> Path:
    """生成 demo/index.html；不依赖服务器和网络。"""
    out_path = Path(out_path) if out_path else DEFAULT_DEMO
    out_path.parent.mkdir(parents=True, exist_ok=True)

    overview = reconcile.overview(conn)
    training = overview["training"]
    visits = overview["visits"]
    training_run = training["run"]
    visits_run = visits["run"]
    status = training["status"]

    raw = training_run["raw_rows"] if training_run else 0
    accepted = training_run["accepted_rows"] if training_run else 0
    rejected = training_run["rejected_rows"] if training_run else 0
    complete_rate = (status["completed"] / accepted * 100) if accepted else 0

    training_exceptions, _ = reconcile.query_exceptions(
        conn, "training", page=1, page_size=1000
    )
    training_exception_rows = []
    for item in training_exceptions:
        row = item.get("raw") if isinstance(item.get("raw"), list) else [""] * 5
        training_exception_rows.append(
            [
                item["line_number"],
                row[0],
                row[1],
                row[2],
                row[3],
                row[4],
                f"{item['rule_id']} {item['rule_label']}",
            ]
        )

    visits_exceptions, _ = reconcile.query_exceptions(
        conn, "visits", page=1, page_size=1000
    )
    visit_exception_rows = [
        [
            item["source_file"],
            item["line_number"],
            item["record_id"],
            item["rule_id"],
            item["rule_label"],
            item["reason"],
        ]
        for item in visits_exceptions
    ]

    tasks, _ = reconcile.query_training_records(conn, page=1, page_size=20)
    task_rows = [
        [
            item["employee_id"],
            item["department"],
            item["course"],
            item["version"],
            item["due_date"],
            item["completed"],
            item["status"],
        ]
        for item in tasks
    ]
    recent_visits, _ = reconcile.query_visits(conn, page=1, page_size=20)
    recent_visit_rows = [
        [
            item["visit_date"],
            item["rep_name"],
            item["region"],
            item["hcp_name"],
            item["tier"],
            item["visit_type"],
            item["duration_min"],
        ]
        for item in recent_visits
    ]

    status_rows = [
        ["已完成", status["completed"]],
        ["逾期", status["overdue"]],
        ["待完成", status["pending"]],
        ["接收合计", status["completed"] + status["overdue"] + status["pending"]],
    ]
    department_rows = [
        [
            item["department"],
            item["completed"],
            item["overdue"],
            item["pending"],
            item["total"],
        ]
        for item in training["departments"]
    ]
    by_month_rows = [[item["month"], item["count"]] for item in visits["by_month"]]
    by_tier_rows = [
        [item["tier"], item["hcp_count"], item["count"]] for item in visits["by_tier"]
    ]
    by_region_rows = [
        [item["region"], item["rep_count"], item["count"]]
        for item in visits["by_region"]
    ]

    cards = [
        ("培训原始记录", raw, "muted"),
        ("培训接收", accepted, "good"),
        ("培训隔离", rejected, "warn"),
        ("培训完成率", f"{complete_rate:.1f}%", "teal"),
        ("拜访入库", visits_run["accepted_rows"] if visits_run else 0, "good"),
        ("拜访拒绝", visits_run["rejected_rows"] if visits_run else 0, "warn"),
        ("外键违规", overview["integrity"]["foreign_key_violations"], "muted"),
    ]
    card_html = "".join(
        f'<div class="card {tone}"><div class="card-value">{e(value)}</div><div class="card-label">{e(label)}</div></div>'
        for label, value, tone in cards
    )

    html_text = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>药企数据迁移实施工作台 · 静态快照</title>
<style>
  :root {{
    --navy: #14354d;
    --teal: #0e7c86;
    --ink: #1f2d33;
    --muted: #5c6b73;
    --line: #dce6ea;
    --bg: #f4f7f8;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: "Microsoft YaHei", "Segoe UI", sans-serif; line-height: 1.55; }}
  .page {{ max-width: 1240px; margin: 0 auto; padding: 28px 20px 60px; }}
  header {{ background: var(--navy); color: #fff; border-radius: 14px; padding: 26px 28px; }}
  header h1 {{ margin: 0 0 8px; font-size: 26px; letter-spacing: .5px; }}
  header p {{ margin: 0; color: #cfe3ea; }}
  .meta {{ display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; }}
  .pill {{ background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.22); padding: 4px 10px; border-radius: 999px; font-size: 12px; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 18px 0; }}
  .card {{ background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 16px 18px; border-top: 4px solid var(--teal); }}
  .card.warn {{ border-top-color: #d98b2b; }}
  .card.muted {{ border-top-color: #8aa0aa; }}
  .card-value {{ font-size: 26px; font-weight: 700; color: var(--navy); }}
  .card-label {{ color: var(--muted); font-size: 13px; margin-top: 2px; }}
  section {{ background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 20px 22px; margin: 16px 0; }}
  section h2 {{ margin: 0 0 6px; font-size: 19px; color: var(--navy); }}
  section .note {{ color: var(--muted); font-size: 13px; margin: 0 0 12px; }}
  .grid-two {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 18px; align-items: start; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th {{ background: #eef5f7; color: var(--navy); text-align: left; padding: 8px 10px; border-bottom: 1px solid var(--line); white-space: nowrap; }}
  td {{ padding: 7px 10px; border-bottom: 1px solid #eef2f4; vertical-align: top; }}
  tr:hover td {{ background: #f8fbfc; }}
  .empty {{ color: var(--muted); }}
  .footer {{ color: var(--muted); font-size: 13px; margin-top: 18px; }}
  code {{ background: #eef3f5; padding: 2px 6px; border-radius: 5px; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; background: #e8f4f6; color: var(--teal); font-size: 12px; }}
  .badge.normal {{ background: #eef3f5; color: var(--muted); }}
</style>
</head>
<body>
<div class="page">
  <header>
    <h1>药企数据迁移实施工作台</h1>
    <p>药企培训台账 + 医药代表拜访数据，本地演示项目</p>
    <div class="meta">
      <span class="pill">静态快照</span>
      <span class="pill">统计日 {e(overview['reference_date'])}</span>
      <span class="pill">合成数据</span>
    </div>
  </header>

  <div class="cards">{card_html}</div>

  <section>
    <h2>培训台账</h2>
    <p class="note">原始 {e(raw)} 条，接收 {e(accepted)} 条，隔离 {e(rejected)} 条；状态按统计日计算。</p>
    <div class="grid-two">
      <div>
        <h3>任务状态</h3>
        {table(["状态", "数量"], status_rows)}
      </div>
      <div>
        <h3>按部门</h3>
        {table(["部门", "已完成", "逾期", "待完成", "合计"], department_rows)}
      </div>
    </div>
    <h3>前 20 条培训任务</h3>
    {table(["员工", "部门", "课程", "版本", "截止日", "完成标记", "状态"], task_rows)}
  </section>

  <section>
    <h2>培训异常明细（{len(training_exception_rows)} 条）</h2>
    <p class="note">源行号对应 培训记录.csv 的数据行；原因需由培训管理员核实后再处理。</p>
    {table(["源行", "原工号", "课程", "版本", "截止日", "完成标记", "规则"], training_exception_rows)}
  </section>

  <section>
    <h2>医药代表拜访</h2>
    <p class="note">原始 {e(visits_run['raw_rows'] if visits_run else 0)} 条，成功入库 {e(visits_run['accepted_rows'] if visits_run else 0)} 条，拒绝 {e(visits_run['rejected_rows'] if visits_run else 0)} 条。</p>
    <div class="grid-two">
      <div>
        <h3>按月</h3>
        {table(["月份", "拜访次数"], by_month_rows)}
      </div>
      <div>
        <h3>按医生分级</h3>
        {table(["分级", "医生数", "拜访次数"], by_tier_rows)}
      </div>
      <div>
        <h3>按区域</h3>
        {table(["区域", "代表数", "拜访次数"], by_region_rows)}
      </div>
      <div>
        <h3>表行数</h3>
        {table(["表", "行数"], [["医生 hcp", visits["tables"]["hcp"]], ["代表 rep", visits["tables"]["rep"]], ["拜访 visit", visits["tables"]["visit"]]])}
      </div>
    </div>
    <h3>最近 20 条拜访</h3>
    {table(["日期", "代表", "区域", "医生", "分级", "类型", "时长"], recent_visit_rows)}
  </section>

  <section>
    <h2>拜访拒绝明细（{len(visit_exception_rows)} 条）</h2>
    <p class="note">每条记录都保留源文件和原始行号，可从迁移日志追溯到原表。</p>
    {table(["源文件", "行号", "记录 ID", "规则编号", "规则", "原因"], visit_exception_rows)}
  </section>

  <section>
    <h2>怎么看交互版和交付物</h2>
    <p>交互看板：在项目目录运行 <code>python -m pharma_workbench serve</code>，然后打开 <code>http://127.0.0.1:8000</code>。</p>
    <p>总览工作簿位于 <code>deliverables/实施总览.xlsx</code>。</p>
    <p class="footer">数据全部为合成数据，仅用于本地演示。</p>
  </section>
</div>
</body>
</html>
"""
    out_path.write_text(html_text, encoding="utf-8")
    return out_path
