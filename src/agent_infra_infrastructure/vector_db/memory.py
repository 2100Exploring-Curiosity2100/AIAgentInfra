from typing import Any, Dict, List, Optional

import structlog

from .base import BaseVectorStore, SearchResult, cosine_similarity

logger = structlog.stdlib.get_logger(__name__)


class InMemoryVectorStore(BaseVectorStore):
    """基于内存的向量存储，使用余弦相似度搜索，无外部依赖"""

    def __init__(self, dimension: int = 1536) -> None:
        self.dimension = dimension
        self._vectors: Dict[str, List[float]] = {}
        self._metadata: Dict[str, Dict[str, Any]] = {}

    async def upsert(self, id: str, vector: List[float], metadata: Optional[Dict[str, Any]] = None) -> None:
        """插入或更新向量"""
        self._vectors[id] = vector
        self._metadata[id] = metadata or {}

    async def search(self, vector: List[float], top_k: int = 5) -> List[SearchResult]:
        """搜索最相似的向量"""
        if not self._vectors:
            return []

        scores: List[tuple] = []
        for doc_id, doc_vector in self._vectors.items():
            score = cosine_similarity(vector, doc_vector)
            scores.append((doc_id, score))

        scores.sort(key=lambda x: x[1], reverse=True)

        results: List[SearchResult] = []
        for doc_id, score in scores[:top_k]:
            results.append(SearchResult(
                id=doc_id,
                score=score,
                metadata=self._metadata.get(doc_id, {}),
            ))
        return results

    async def delete(self, ids: List[str]) -> None:
        """删除指定 ID 的向量"""
        for doc_id in ids:
            self._vectors.pop(doc_id, None)
            self._metadata.pop(doc_id, None)
