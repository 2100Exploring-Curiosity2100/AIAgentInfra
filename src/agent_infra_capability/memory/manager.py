from typing import Dict, List, Optional

import structlog

from .base import BaseMemory
from .short_term import ShortTermMemory
from .episodic import EpisodicMemory
from .semantic import SemanticMemory
from ..models import MemoryItem, MemoryType

logger = structlog.get_logger(__name__)


class MemoryManager:
    """记忆管理器，编排三层记忆系统，自动路由到合适的记忆层"""

    def __init__(
        self,
        short_term_max_items: int = 1000,
        episodic_ttl: int = 3600,
        semantic_top_k: int = 5,
        redis_url: Optional[str] = None,
        vector_store_url: Optional[str] = None,
    ):
        self._short_term = ShortTermMemory(max_items=short_term_max_items)
        self._episodic = EpisodicMemory(ttl=episodic_ttl, redis_url=redis_url)
        self._semantic = SemanticMemory(top_k=semantic_top_k, vector_store_url=vector_store_url)
        self._layers: Dict[MemoryType, BaseMemory] = {
            MemoryType.SHORT_TERM: self._short_term,
            MemoryType.EPISODIC: self._episodic,
            MemoryType.SEMANTIC: self._semantic,
        }
        logger.info(
            "记忆管理器初始化完成",
            short_term_max_items=short_term_max_items,
            episodic_ttl=episodic_ttl,
        )

    async def store(self, item: MemoryItem) -> None:
        """存储记忆条目，根据memory_type自动路由到对应记忆层"""
        layer = self._layers.get(item.memory_type)
        if layer is None:
            logger.error("未知的记忆类型", memory_type=item.memory_type)
            raise ValueError(f"未知的记忆类型: {item.memory_type}")
        await layer.store(key=item.id, item=item)
        logger.debug("记忆存储成功", item_id=item.id, memory_type=item.memory_type.value)

    async def retrieve(self, query: str, top_k: int = 5) -> List[MemoryItem]:
        """从所有记忆层检索，合并结果"""
        all_results: List[MemoryItem] = []
        for memory_type, layer in self._layers.items():
            try:
                results = await layer.search(query, top_k=top_k)
                all_results.extend(results)
            except Exception as e:
                logger.warning("记忆层检索失败", memory_type=memory_type.value, error=str(e))

        all_results.sort(key=lambda x: x.timestamp, reverse=True)
        return all_results[:top_k]

    async def get_context(self, session_id: str) -> Dict[str, List[MemoryItem]]:
        """根据会话ID构建完整上下文，从所有记忆层获取"""
        context: Dict[str, List[MemoryItem]] = {}
        for memory_type, layer in self._layers.items():
            try:
                results = await layer.search(session_id, top_k=10)
                context[memory_type.value] = results
            except Exception as e:
                logger.warning("获取上下文失败", memory_type=memory_type.value, error=str(e))
                context[memory_type.value] = []
        return context

    async def clear_all(self) -> None:
        """清空所有记忆层"""
        for memory_type, layer in self._layers.items():
            try:
                await layer.clear()
            except Exception as e:
                logger.warning("清空记忆层失败", memory_type=memory_type.value, error=str(e))

    @property
    def short_term(self) -> ShortTermMemory:
        """获取短期记忆实例"""
        return self._short_term

    @property
    def episodic(self) -> EpisodicMemory:
        """获取情景记忆实例"""
        return self._episodic

    @property
    def semantic(self) -> SemanticMemory:
        """获取语义记忆实例"""
        return self._semantic
