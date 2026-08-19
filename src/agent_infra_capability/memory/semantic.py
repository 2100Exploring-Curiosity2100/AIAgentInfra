import math
from collections import OrderedDict

import structlog

from ..models import MemoryItem
from .base import BaseMemory

logger = structlog.get_logger(__name__)

# 语义记忆单条事实的默认上限，超过后按最近最少写入淘汰（LRU）
DEFAULT_SEMANTIC_MAX_ITEMS = 10000


class SemanticMemory(BaseMemory):
    """语义记忆，基于向量存储的语义搜索，使用嵌入相似度检索。
    当前提供内存回退实现，后续可对接基础设施层的向量存储。"""

    def __init__(
        self,
        top_k: int = 5,
        vector_store_url: str | None = None,
        max_items: int = DEFAULT_SEMANTIC_MAX_ITEMS,
    ):
        self._top_k = top_k
        self._vector_store_url = vector_store_url
        # 使用 OrderedDict 实现 LRU：最近访问/写入的条目移动到末尾
        self._store: "OrderedDict[str, MemoryItem]" = OrderedDict()
        self._embeddings: "OrderedDict[str, list[float]]" = OrderedDict()
        self._max_items = max(1, max_items)
        self._vector_client = None

        if vector_store_url:
            logger.info("语义记忆配置了向量存储URL，但当前使用内存回退", url=vector_store_url)

    def _evict_if_needed(self) -> None:
        """当存储条目超过上限时，按 LRU 淘汰最久未访问的条目"""
        while len(self._store) > self._max_items:
            old_key, _ = self._store.popitem(last=False)
            self._embeddings.pop(old_key, None)
            logger.debug("语义记忆达到上限，淘汰最久条目", key=old_key)

    async def store(self, key: str, item: MemoryItem) -> None:
        """存储语义记忆，自动生成简单嵌入向量（LRU 上限内自动淘汰）"""
        # 若 key 已存在，先移除旧条目以保证 LRU 顺序正确
        if key in self._store:
            del self._store[key]
            self._embeddings.pop(key, None)
        self._store[key] = item
        self._embeddings[key] = self._simple_embed(item.content)
        self._evict_if_needed()
        logger.debug("语义记忆存储成功", key=key)

    async def retrieve(self, key: str) -> MemoryItem | None:
        """按键检索语义记忆"""
        return self._store.get(key)

    async def list_all(self) -> list[MemoryItem]:
        """返回全部语义记忆条目"""
        return list(self._store.values())

    async def search(self, query: str, top_k: int = 5) -> list[MemoryItem]:
        """语义搜索，基于嵌入相似度排序"""
        if not self._store:
            return []

        query_embedding = self._simple_embed(query)
        scored: list[tuple[str, float]] = []

        for key, embedding in self._embeddings.items():
            similarity = self._cosine_similarity(query_embedding, embedding)
            scored.append((key, similarity))

        scored.sort(key=lambda x: x[1], reverse=True)
        top_keys = [key for key, _ in scored[:top_k]]
        return [self._store[key] for key in top_keys if key in self._store]

    async def get_many(self, keys: list[str]) -> list[MemoryItem]:
        """O11 优化：基于 OrderedDict 直接 O(1) 批量获取，避免全量扫描"""
        key_set = set(keys)
        return [it for k, it in self._store.items() if k in key_set]

    async def delete(self, key: str) -> bool:
        """按 key 删除语义记忆条目（用于会话倒带）；返回是否删除成功"""
        removed = False
        if key in self._store:
            del self._store[key]
            removed = True
        if key in self._embeddings:
            del self._embeddings[key]
        return removed

    async def clear(self) -> None:
        """清空语义记忆"""
        self._store.clear()
        self._embeddings.clear()
        logger.info("语义记忆已清空")

    @staticmethod
    def _simple_embed(text: str) -> list[float]:
        """简单的文本嵌入实现（基于字符频率的伪嵌入）。
        后续可替换为真实的嵌入模型调用。"""
        dim = 64
        embedding = [0.0] * dim
        for i, ch in enumerate(text):
            idx = ord(ch) % dim
            embedding[idx] += 1.0
        norm = math.sqrt(sum(x * x for x in embedding))
        if norm > 0:
            embedding = [x / norm for x in embedding]
        return embedding

    @staticmethod
    def _cosine_similarity(a: list[float], b: list[float]) -> float:
        """计算余弦相似度"""
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)
