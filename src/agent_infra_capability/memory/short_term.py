from collections import OrderedDict
from typing import List, Optional

import structlog

from .base import BaseMemory
from ..models import MemoryItem, MemoryType

logger = structlog.get_logger(__name__)


class ShortTermMemory(BaseMemory):
    """短期记忆，基于内存字典实现，会话级别，满时自动淘汰最旧条目"""

    def __init__(self, max_items: int = 1000):
        self._max_items = max_items
        self._store: OrderedDict[str, MemoryItem] = OrderedDict()

    async def store(self, key: str, item: MemoryItem) -> None:
        """存储记忆条目，满时淘汰最旧的"""
        if len(self._store) >= self._max_items and key not in self._store:
            evicted_key, _ = self._store.popitem(last=False)
            logger.debug("短期记忆淘汰旧条目", evicted_key=evicted_key)
        self._store[key] = item
        self._store.move_to_end(key)
        logger.debug("短期记忆存储成功", key=key)

    async def retrieve(self, key: str) -> Optional[MemoryItem]:
        """检索记忆条目"""
        item = self._store.get(key)
        if item:
            self._store.move_to_end(key)
        return item

    async def search(self, query: str, top_k: int = 5) -> List[MemoryItem]:
        """搜索记忆条目（简单关键词匹配）"""
        results = []
        query_lower = query.lower()
        for item in self._store.values():
            if query_lower in item.content.lower():
                results.append(item)
            if len(results) >= top_k:
                break
        return results

    async def clear(self) -> None:
        """清空短期记忆"""
        self._store.clear()
        logger.info("短期记忆已清空")

    @property
    def size(self) -> int:
        """当前存储条目数"""
        return len(self._store)

    @property
    def max_items(self) -> int:
        """最大条目数"""
        return self._max_items
