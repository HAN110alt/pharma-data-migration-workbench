"""把两个数据域的迁移串起来。"""

from __future__ import annotations

import sqlite3

from .db import RunResult
from .training import migrate_training
from .visits import migrate_visits


def migrate_all(
    conn: sqlite3.Connection, reference_date: str | None = None
) -> list[RunResult]:
    """先培训后台账、再拜访；两个数据集各自一个事务。"""
    return [
        migrate_training(conn, reference_date=reference_date),
        migrate_visits(conn),
    ]
