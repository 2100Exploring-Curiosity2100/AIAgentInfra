from __future__ import annotations

import structlog
from pydantic import BaseModel, Field

from ..models import MemoryItem, MemoryType

logger = structlog.get_logger(__name__)

PROMOTION_PATH: dict[MemoryType, MemoryType] = {
    MemoryType.SHORT_TERM: MemoryType.EPISODIC,
    MemoryType.EPISODIC: MemoryType.SEMANTIC,
}


class ConsolidationPolicy(BaseModel):
    """记忆整合策略"""
    promote_access_threshold: int = Field(default=3, description="提升所需的访问次数阈值")
    promote_importance_threshold: float = Field(default=0.7, description="提升所需的重要性阈值")
    decay_factor: float = Field(default=0.9, description="重要性衰减因子")
    forget_threshold: float = Field(default=0.1, description="遗忘阈值（衰减后低于此值遗忘）")


class MemoryConsolidator:
    """记忆整合器：按策略对记忆条目进行提升/保留/遗忘三分类"""

    def __init__(self, policy: ConsolidationPolicy | None = None) -> None:
        self._policy = policy or ConsolidationPolicy()

    @property
    def policy(self) -> ConsolidationPolicy:
        """当前整合策略"""
        return self._policy

    def consolidate(
        self, items: list[MemoryItem], access_counts: dict[str, int]
    ) -> dict[str, list[MemoryItem]]:
        """整合记忆：访问次数或重要性达阈值→提升到上一层；
        全部条目重要性乘衰减因子，衰减后低于遗忘阈值→遗忘；其余保留"""
        result: dict[str, list[MemoryItem]] = {"promote": [], "keep": [], "forget": []}
        for item in items:
            access_count = access_counts.get(item.id, 0)
            should_promote = (
                access_count >= self._policy.promote_access_threshold
                or item.importance >= self._policy.promote_importance_threshold
            )
            item.importance *= self._policy.decay_factor

            next_type = PROMOTION_PATH.get(item.memory_type)
            if should_promote and next_type is not None:
                item.memory_type = next_type
                result["promote"].append(item)
            elif item.importance < self._policy.forget_threshold:
                result["forget"].append(item)
            else:
                result["keep"].append(item)

        logger.debug(
            "记忆整合完成",
            promote=len(result["promote"]),
            keep=len(result["keep"]),
            forget=len(result["forget"]),
        )
        return result
