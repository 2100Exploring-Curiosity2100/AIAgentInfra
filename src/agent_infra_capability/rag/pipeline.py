import math
from typing import Dict, List, Optional

import structlog

from ..models import RAGChunk

logger = structlog.get_logger(__name__)


class EmbeddingPipeline:
    """嵌入管线，负责为文档块生成嵌入向量并存储到向量数据库"""

    def __init__(self, vector_store_url: Optional[str] = None):
        self._vector_store_url = vector_store_url
        self._store: Dict[str, RAGChunk] = {}

    async def embed_chunks(self, chunks: List[RAGChunk]) -> List[RAGChunk]:
        """为文档块生成嵌入向量"""
        embedded_chunks = []
        for chunk in chunks:
            embedding = self._simple_embed(chunk.content)
            embedded_chunk = chunk.model_copy(update={"embedding": embedding})
            embedded_chunks.append(embedded_chunk)
        logger.debug("嵌入向量生成完成", total_chunks=len(embedded_chunks))
        return embedded_chunks

    async def store_chunks(self, chunks: List[RAGChunk]) -> None:
        """存储文档块到向量数据库（当前使用内存存储）"""
        for chunk in chunks:
            self._store[chunk.id] = chunk
        logger.info("文档块存储完成", total_chunks=len(chunks))

    async def search_similar(self, query_embedding: List[float], top_k: int = 5) -> List[RAGChunk]:
        """搜索与查询嵌入最相似的文档块"""
        if not self._store:
            return []

        scored = []
        for chunk in self._store.values():
            if chunk.embedding is None:
                continue
            similarity = self._cosine_similarity(query_embedding, chunk.embedding)
            scored.append((chunk, similarity))

        scored.sort(key=lambda x: x[1], reverse=True)
        return [chunk for chunk, _ in scored[:top_k]]

    async def process_and_store(self, chunks: List[RAGChunk]) -> List[RAGChunk]:
        """处理文档块：生成嵌入并存储"""
        embedded = await self.embed_chunks(chunks)
        await self.store_chunks(embedded)
        return embedded

    @staticmethod
    def _simple_embed(text: str) -> List[float]:
        """简单的文本嵌入实现（基于字符频率的伪嵌入）"""
        dim = 64
        embedding = [0.0] * dim
        for ch in text:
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
