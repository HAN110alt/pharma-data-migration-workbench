"""一键执行：检查数据 -> 迁移 -> 测试 -> 工作簿 -> 静态演示。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pharma_workbench import db, demo, pipeline, reports  # noqa: E402

REQUIRED_RAW = [
    "员工名册.csv",
    "培训记录.csv",
    "hcp.csv",
    "rep.csv",
    "visit.csv",
]


def ensure_raw_data() -> None:
    missing = [name for name in REQUIRED_RAW if not (db.RAW_DIR / name).exists()]
    if not missing:
        return
    print("缺少原始数据，先生成合成数据：", "、".join(missing))
    subprocess.run(
        [sys.executable, str(BASE_DIR / "scripts" / "generate_training.py")],
        cwd=BASE_DIR,
        check=True,
    )
    subprocess.run(
        [sys.executable, str(BASE_DIR / "scripts" / "generate_visits.py")],
        cwd=BASE_DIR,
        check=True,
    )


def main() -> int:
    ensure_raw_data()

    conn = db.connect()
    db.init_schema(conn)
    try:
        results = pipeline.migrate_all(conn)
        for result in results:
            print(
                f"{result.dataset}: 原始 {result.raw_rows}，接收 {result.accepted_rows}，"
                f"拒绝 {result.rejected_rows}，耗时 {result.duration_ms} ms"
            )
    finally:
        conn.close()

    print("\n运行测试 ...")
    subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=BASE_DIR,
        check=True,
    )

    conn = db.connect()
    try:
        workbook = reports.build_summary_workbook(conn)
        log_csv = reports.export_log_csv(conn)
        static_demo = demo.build_static_demo(conn)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

    print(f"\n总览工作簿：{workbook}")
    print(f"拒绝日志：{log_csv}")
    print(f"静态演示：{static_demo}")
    print("\n全部完成。交互看板：python -m pharma_workbench serve")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
