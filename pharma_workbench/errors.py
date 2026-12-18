"""项目内的业务异常。

MigrationError 用于源文件结构、表头或参考数据本身有问题的情况：
这类问题会直接让本次迁移失败并回滚，不当作某一行数据质量问题。
"""

from __future__ import annotations


class MigrationError(RuntimeError):
    """迁移无法继续时抛出。"""
