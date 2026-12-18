"""命令行入口：migrate / serve / report / demo / validate。"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from . import db, demo, pipeline, reconcile, web
from .errors import MigrationError
from .training import migrate_training
from .visits import migrate_visits


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pharma_workbench",
        description="药企数据迁移实施工作台：培训台账 + 医药代表拜访",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_migrate = sub.add_parser("migrate", help="执行迁移")
    p_migrate.add_argument(
        "--dataset",
        choices=["training", "visits", "all"],
        default="all",
        help="迁移哪个数据集，默认 all",
    )
    p_migrate.add_argument("--reference-date", default=None, help="培训统计日，默认读配置")
    p_migrate.add_argument("--db", default=None, help="数据库路径，默认 data/migration_demo.db")

    p_serve = sub.add_parser("serve", help="启动本地看板")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--db", default=None)

    p_report = sub.add_parser("report", help="生成总览工作簿和拒绝日志 CSV")
    p_report.add_argument("--db", default=None)
    p_report.add_argument("--out", default=None, help="总览工作簿输出路径")

    p_demo = sub.add_parser("demo", help="生成可直接打开的静态演示页")
    p_demo.add_argument("--db", default=None)
    p_demo.add_argument("--out", default=None, help="静态演示输出路径")

    p_validate = sub.add_parser("validate", help="执行验收检查")
    p_validate.add_argument("--db", default=None)

    p_status = sub.add_parser("status", help="查看培训任务在指定统计日的状态")
    p_status.add_argument("--db", default=None)
    p_status.add_argument(
        "--reference-date", default=None, help="不传时使用最近一次迁移的统计日"
    )

    return parser


def _connect(db_path: str | None) -> sqlite3.Connection:
    conn = db.connect(db_path)
    db.init_schema(conn)
    return conn


def _print_result(result: db.RunResult) -> None:
    print(
        f"{result.dataset} 迁移完成：原始 {result.raw_rows}，"
        f"接收 {result.accepted_rows}，拒绝 {result.rejected_rows}，"
        f"耗时 {result.duration_ms} ms"
    )


def cmd_migrate(args: argparse.Namespace) -> int:
    conn = _connect(args.db)
    try:
        if args.dataset == "training":
            _print_result(migrate_training(conn, reference_date=args.reference_date))
        elif args.dataset == "visits":
            _print_result(migrate_visits(conn))
        else:
            for result in pipeline.migrate_all(conn, reference_date=args.reference_date):
                _print_result(result)
    finally:
        conn.close()
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    web.serve(args.host, args.port, args.db)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    # 只有生成 Excel 时才会用到 openpyxl；迁移和看板不依赖它。
    from . import reports

    conn = _connect(args.db)
    try:
        workbook = reports.build_summary_workbook(conn, args.out)
        log_csv = reports.export_log_csv(conn)
        print(f"总览工作簿：{workbook}")
        print(f"拒绝日志：{log_csv}")
    finally:
        conn.close()
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    conn = _connect(args.db)
    try:
        path = demo.build_static_demo(conn, args.out)
        print(f"静态演示：{path}")
    finally:
        conn.close()
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    conn = _connect(args.db)
    try:
        checks = reconcile.uat_checks(conn)
        failed = [item for item in checks if not item["passed"]]
        for item in failed:
            print(
                f"未通过 {item['id']} {item['name']}：预期 {item['expected']}，"
                f"实际 {item['actual']}"
            )
        print(f"验收检查：{len(checks) - len(failed)}/{len(checks)} 通过")
        return 1 if failed else 0
    finally:
        conn.close()


def cmd_status(args: argparse.Namespace) -> int:
    conn = _connect(args.db)
    try:
        reference_date = args.reference_date or reconcile.training_reference_date(conn)
        status = reconcile.training_status_counts(conn, reference_date)
        print(f"统计日：{reference_date}")
        print(
            f"已完成 {status['completed']}，逾期 {status['overdue']}，"
            f"待完成 {status['pending']}，合计 "
            f"{status['completed'] + status['overdue'] + status['pending']}"
        )
    finally:
        conn.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handlers = {
        "migrate": cmd_migrate,
        "serve": cmd_serve,
        "report": cmd_report,
        "demo": cmd_demo,
        "validate": cmd_validate,
        "status": cmd_status,
    }
    try:
        return handlers[args.command](args)
    except MigrationError as error:
        print(f"迁移失败：{error}")
        return 2
