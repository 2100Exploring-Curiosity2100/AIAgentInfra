import math
from typing import Dict, List, Optional, Tuple

import structlog

from .base import BaseMemory
from ..models import MemoryItem, MemoryType

logger = structlog.get_logger(__name__)


class SemanticMemory(BaseMemory):
    """语义记忆，基于向量存储的语义搜索，使用嵌入相似度检索。
    当前提供内存回退实现，后续可对接基础设施层的向量存储。"""

    def __init__(self, top_k: int = 5, vector_store_url: Optional[str] = None):
        self._top_k = top_k
        self._vector_store_url = vector_store_url
        self._store: Dict[str, MemoryItem] = {}
        self._embeddings: Dict[str, List[float]] = {}
        self._vector_client = None

        if vector_store_url:
            logger.info("语义记忆配置了向量存储URL，但当前使用内存回退", url=vector_store_url)

    async def store(self, key: str, item: MemoryItem) -> None:
        """存储语义记忆，自动生成简单嵌入向量"""
        self._store[key] = item
        self._embeddings[key] = self._simple_embed(item.content)
        logger.debug("语义记忆存储成功", key=key)

    async def retrieve(self, key: str) -> Optional[MemoryItem]:
        """按键检索语义记忆"""
        return self._store.get(key)

    async def search(self, query: str, top_k: int = 5) -> List[MemoryItem]:
        """语义搜索，基于嵌入相似度排序"""
        if not self._store:
            return []

        query_embedding = self._simple_embed(query)
        scored: List[Tuple[str, float]] = []

        for key, embedding in self._embeddings.items():
            similarity = self._cosine_similarity(query_embedding, embedding)
            scored.append((key, similarity))

        scored.sort(key=lambda x: x[1], reverse=True)
        top_keys = [key for key, _ in scored[:top_k]]
        return [self._store[key] for key in top_keys if key in self._store]

    async def clear(self) -> None:
        """清空语义记忆"""
        self._store.clear()
        self._embeddings.clear()
        logger.info("语义记忆已清空")

    @staticmethod
    def _simple_embed(text: str) -> List[float]:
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
    def _cosine_similarity(a: List[float], b: List[float]) -> float:
        """计算余弦相似度"""
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)
