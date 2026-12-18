"""读取规则配置，给迁移日志和报表提供统一的规则名称。"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
RULES_PATH = BASE_DIR / "config" / "rules.json"


@lru_cache(maxsize=1)
def load_rules() -> dict:
    """加载 config/rules.json；配置只读，不需要每次请求重新解析。"""
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


def default_reference_date() -> str:
    """培训任务的默认统计日。"""
    return load_rules()["reference_date"]


def dataset_config(dataset: str) -> dict:
    """返回某个数据集的标题、源文件和规则定义。"""
    return load_rules()["datasets"][dataset]


def rules_for(dataset: str) -> dict[str, dict[str, str]]:
    """返回 {规则编号: {label, description}}。"""
    return dataset_config(dataset)["rules"]


def rule_label(dataset: str, rule_id: str) -> str:
    """取规则的中文短名；未知规则直接返回编号，方便排查。"""
    return rules_for(dataset).get(rule_id, {}).get("label", rule_id)
