from __future__ import annotations

from enum import Enum

import structlog

from ..models import MemoryItem, MemoryType

logger = structlog.get_logger(__name__)

RELATIONAL_KEYWORDS: tuple[str, ...] = (
    "关系",
    "关联",
    "相关",
    "related",
    "relation",
    "relationship",
)

KEYWORD_QUERY_MAX_WORDS = 3


class QueryKind(str, Enum):
    """查询类型枚举"""
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    RELATIONAL = "relational"


class MemoryRouter:
    """记忆路由器：查询分类与存储层路由（规则版）"""

    def classify(self, query: str) -> QueryKind:
        """对查询分类：含关系类关键词→RELATIONAL；短查询→KEYWORD；否则SEMANTIC"""
        query_lower = query.lower()
        if any(keyword in query_lower for keyword in RELATIONAL_KEYWORDS):
            return QueryKind.RELATIONAL
        if len(query.split()) <= KEYWORD_QUERY_MAX_WORDS:
            return QueryKind.KEYWORD
        return QueryKind.SEMANTIC

    def route(self, item: MemoryItem) -> MemoryType:
        """路由记忆条目到目标层：已设置memory_type则直接返回，否则按启发式判定"""
        memory_type: MemoryType | None = getattr(item, "memory_type", None)
        if memory_type is not None:
            return memory_type
        if item.importance >= 0.8:
            return MemoryType.SEMANTIC
        if item.relationships:
            return MemoryType.GRAPH
        return MemoryType.SHORT_TERM
