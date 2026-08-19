"""数据分级模块

提供金融场景数据分级枚举、基于正则启发式的数据分级器，以及分级
处理策略（RESTRICTED 禁入 RAG/记忆、CONFIDENTIAL 及以上日志自动脱敏）。
"""

import re
from enum import Enum

import structlog

logger = structlog.get_logger(__name__)


class DataClassification(str, Enum):
    """数据分级标签（严格程度递增）"""

    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


_SEVERITY: dict[DataClassification, int] = {
    DataClassification.PUBLIC: 0,
    DataClassification.INTERNAL: 1,
    DataClassification.CONFIDENTIAL: 2,
    DataClassification.RESTRICTED: 3,
}

# PII 识别正则（与 guardrails.PIIFilter 同思路，独立维护避免跨模块强依赖）
_PII_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("id_card", re.compile(r"(?<![0-9Xx])\d{14}\d{3}[0-9Xx](?![0-9Xx])")),
    ("bank_card", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
    ("phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")),
]

# 金融敏感关键词（命中即视为受限级数据）
_FINANCIAL_KEYWORDS = re.compile(r"账户|账号|交易|转账|汇款|余额|持仓|开户|清算|风控额度")

# 日志脱敏规则（身份证 → 银行卡 → 手机号 → 邮箱，避免长号码被误匹配）
_MASK_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "id_card",
        re.compile(r"(?<![0-9Xx])(\d{6})\d{8}(\d{3}[0-9Xx])(?![0-9Xx])"),
        r"\1********\2",
    ),
    ("bank_card", re.compile(r"(?<!\d)(\d{4})\d{8,11}(\d{4})(?!\d)"), r"\1********\2"),
    ("phone", re.compile(r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)"), r"\1****\2"),
    (
        "email",
        re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)"),
        r"\1***\2",
    ),
]


class DataClassifier:
    """正则启发式数据分级器

    金融敏感关键词 → RESTRICTED；含 PII（手机号/身份证/银行卡/邮箱）
    → CONFIDENTIAL；其余默认 INTERNAL。
    """

    def __init__(self) -> None:
        self._logger = logger.bind(component="DataClassifier")

    def classify(self, text: str) -> DataClassification:
        """按启发式规则对文本分级"""
        matched_keyword = _FINANCIAL_KEYWORDS.search(text)
        if matched_keyword:
            self._logger.info("金融关键词命中，判定受限级", keyword=matched_keyword.group())
            return DataClassification.RESTRICTED
        for rule_name, pattern in _PII_PATTERNS:
            if pattern.search(text):
                self._logger.info("PII 命中，判定机密级", rule=rule_name)
                return DataClassification.CONFIDENTIAL
        return DataClassification.INTERNAL


class ClassificationPolicy:
    """分级处理策略：RAG/记忆准入控制与日志自动脱敏"""

    def __init__(self) -> None:
        self._logger = logger.bind(component="ClassificationPolicy")

    def allow_rag(self, classification: DataClassification) -> bool:
        """RESTRICTED 级数据禁止进入 RAG/长期记忆"""
        return classification is not DataClassification.RESTRICTED

    def sanitize_for_log(self, text: str, classification: DataClassification) -> str:
        """CONFIDENTIAL 及以上分级的文本写日志前自动脱敏"""
        if _SEVERITY[classification] < _SEVERITY[DataClassification.CONFIDENTIAL]:
            return text
        for rule_name, pattern, repl in _MASK_RULES:
            text, count = pattern.subn(repl, text)
            if count:
                self._logger.info("日志脱敏", rule=rule_name, count=count)
        return text
