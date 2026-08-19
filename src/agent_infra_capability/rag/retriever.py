
import structlog

from ..models import RAGChunk
from .cache import EmbeddingCache
from .pipeline import EmbeddingPipeline

logger = structlog.get_logger(__name__)


class SemanticRetriever:
    """语义检索器，基于嵌入相似度进行文档块检索和重排序"""

    def __init__(
        self,
        embedding_pipeline: EmbeddingPipeline,
        top_k: int = 5,
        embedding_cache: EmbeddingCache | None = None,
    ):
        self._pipeline = embedding_pipeline
        self._top_k = top_k
        self._embedding_cache = embedding_cache

    async def _embed_query(self, query: str) -> list[float]:
        """生成查询嵌入，启用缓存时优先命中缓存"""
        if self._embedding_cache is not None:
            cached = await self._embedding_cache.get(query)
            if cached is not None:
                return cached
        embedding = self._pipeline._simple_embed(query)
        if self._embedding_cache is not None:
            await self._embedding_cache.put(query, embedding)
        return embedding

    async def retrieve(self, query: str, top_k: int | None = None) -> list[RAGChunk]:
        """语义检索，返回与查询最相关的文档块"""
        k = top_k or self._top_k
        query_embedding = await self._embed_query(query)
        results = await self._pipeline.search_similar(query_embedding, top_k=k)
        logger.debug("语义检索完成", query=query, result_count=len(results))
        return results

    async def rerank(self, query: str, chunks: list[RAGChunk]) -> list[RAGChunk]:
        """重排序检索结果：批量计算全部相似度后再排序"""
        query_embedding = await self._embed_query(query)
        embeddings = [
            chunk.embedding
            if chunk.embedding is not None
            else self._pipeline._simple_embed(chunk.content)
            for chunk in chunks
        ]
        scores = self._pipeline._batch_cosine_similarities(query_embedding, embeddings)
        scored = sorted(zip(chunks, scores), key=lambda x: x[1], reverse=True)
        logger.debug("重排序完成", total_chunks=len(scored))
        return [chunk for chunk, _ in scored]
