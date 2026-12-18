"""SQLite 连接、事务和迁移运行记录。"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
DEFAULT_DB_PATH = DATA_DIR / "migration_demo.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"

DATASETS = ("training", "visits")


@dataclass
class RunResult:
    """一次迁移的结果，CLI、测试和看板都用它。"""

    dataset: str
    run_id: int
    raw_rows: int
    accepted_rows: int
    rejected_rows: int
    duration_ms: int
    table_counts: dict[str, int]


def now_iso() -> str:
    """统一的 UTC 时间字符串，去掉毫秒，便于排序和展示。"""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    """打开数据库；默认使用 data/migration_demo.db。"""
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None 表示由我们自己控制 BEGIN / COMMIT。
    conn = sqlite3.connect(str(path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """建表；重复执行不会破坏已有数据。"""
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[None]:
    """一个短事务；异常时回滚，避免只写了一半。"""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except Exception:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def start_run(
    conn: sqlite3.Connection,
    dataset: str,
    source_files: list[str],
    reference_date: str | None = None,
) -> int:
    """先插入运行记录，后面的日志才能挂到 run_id 上。"""
    started = now_iso()
    cursor = conn.execute(
        """
        INSERT INTO migration_run
            (dataset, started_at, finished_at, reference_date, source_files)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            dataset,
            started,
            started,
            reference_date,
            json.dumps(source_files, ensure_ascii=False),
        ),
    )
    return int(cursor.lastrowid)


def finish_run(
    conn: sqlite3.Connection,
    run_id: int,
    raw_rows: int,
    accepted_rows: int,
    rejected_rows: int,
    duration_ms: int,
) -> None:
    """回填本次运行的数量和耗时。"""
    conn.execute(
        """
        UPDATE migration_run
        SET finished_at = ?, raw_rows = ?, accepted_rows = ?,
            rejected_rows = ?, duration_ms = ?
        WHERE run_id = ?
        """,
        (now_iso(), raw_rows, accepted_rows, rejected_rows, duration_ms, run_id),
    )


def log_rejection(
    conn: sqlite3.Connection,
    *,
    run_id: int,
    dataset: str,
    source_file: str,
    line_number: int,
    record_id: str,
    rule_id: str,
    reason: str,
    raw_row: object,
) -> None:
    """写一条拒绝日志；raw_row 保留原始内容，方便回头核对。"""
    conn.execute(
        """
        INSERT INTO migration_log
            (run_id, dataset, source_file, line_number, record_id, rule_id, reason, raw_row)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            dataset,
            source_file,
            line_number,
            record_id,
            rule_id,
            reason,
            json.dumps(raw_row, ensure_ascii=False),
        ),
    )


def latest_run(conn: sqlite3.Connection, dataset: str) -> sqlite3.Row | None:
    """取某个数据集最近一次运行记录。"""
    return conn.execute(
        "SELECT * FROM migration_run WHERE dataset = ? ORDER BY run_id DESC LIMIT 1",
        (dataset,),
    ).fetchone()


def run_history(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    """按时间倒序返回最近的运行记录。"""
    return conn.execute(
        "SELECT * FROM migration_run ORDER BY run_id DESC LIMIT ?",
        (limit,),
    ).fetchall()


def table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """当前各目标表的行数。"""
    tables = ("employee", "training_record", "hcp", "rep", "visit")
    return {
        table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        for table in tables
    }


def foreign_key_violations(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """SQLite 自带的外键检查。"""
    return conn.execute("PRAGMA foreign_key_check").fetchall()
