import math

import structlog

from ..models import RAGChunk
from .cache import EmbeddingCache

logger = structlog.get_logger(__name__)


class EmbeddingPipeline:
    """嵌入管线，负责为文档块生成嵌入向量并存储到向量数据库"""

    def __init__(
        self,
        vector_store_url: str | None = None,
        embedding_cache: EmbeddingCache | None = None,
    ):
        self._vector_store_url = vector_store_url
        self._embedding_cache = embedding_cache
        self._store: dict[str, RAGChunk] = {}

    async def embed_text(self, text: str) -> list[float]:
        """生成单条文本嵌入，启用缓存时优先命中缓存"""
        if self._embedding_cache is not None:
            cached = await self._embedding_cache.get(text)
            if cached is not None:
                return cached
        embedding = self._simple_embed(text)
        if self._embedding_cache is not None:
            await self._embedding_cache.put(text, embedding)
        return embedding

    async def embed_chunks(self, chunks: list[RAGChunk]) -> list[RAGChunk]:
        """为文档块生成嵌入向量"""
        embedded_chunks = []
        for chunk in chunks:
            embedding = await self.embed_text(chunk.content)
            embedded_chunk = chunk.model_copy(update={"embedding": embedding})
            embedded_chunks.append(embedded_chunk)
        logger.debug("嵌入向量生成完成", total_chunks=len(embedded_chunks))
        return embedded_chunks

    async def store_chunks(self, chunks: list[RAGChunk]) -> None:
        """存储文档块到向量数据库（当前使用内存存储）"""
        for chunk in chunks:
            self._store[chunk.id] = chunk
        logger.info("文档块存储完成", total_chunks=len(chunks))

    async def search_similar(self, query_embedding: list[float], top_k: int = 5) -> list[RAGChunk]:
        """搜索与查询嵌入最相似的文档块（批量计算相似度后排序）"""
        if not self._store:
            return []

        candidates: list[RAGChunk] = []
        embeddings: list[list[float]] = []
        for chunk in self._store.values():
            if chunk.embedding is None:
                continue
            candidates.append(chunk)
            embeddings.append(chunk.embedding)

        scores = self._batch_cosine_similarities(query_embedding, embeddings)
        scored = sorted(zip(candidates, scores), key=lambda x: x[1], reverse=True)
        return [chunk for chunk, _ in scored[:top_k]]

    async def process_and_store(self, chunks: list[RAGChunk]) -> list[RAGChunk]:
        """处理文档块：生成嵌入并存储"""
        embedded = await self.embed_chunks(chunks)
        await self.store_chunks(embedded)
        return embedded

    @staticmethod
    def _simple_embed(text: str) -> list[float]:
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
    def _cosine_similarity(a: list[float], b: list[float]) -> float:
        """计算余弦相似度"""
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    @staticmethod
    def _batch_cosine_similarities(
        query: list[float], vectors: list[list[float]]
    ) -> list[float]:
        """批量计算余弦相似度：查询向量范数只计算一次，一次遍历算完全部分数"""
        norm_q = math.sqrt(sum(x * x for x in query))
        if norm_q == 0:
            return [0.0] * len(vectors)
        scores: list[float] = []
        for vec in vectors:
            dot = sum(x * y for x, y in zip(query, vec))
            norm_v = math.sqrt(sum(y * y for y in vec))
            scores.append(dot / (norm_q * norm_v) if norm_v else 0.0)
        return scores
