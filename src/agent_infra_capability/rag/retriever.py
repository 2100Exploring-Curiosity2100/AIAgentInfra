import math
from typing import List, Optional

import structlog

from ..models import RAGChunk
from .pipeline import EmbeddingPipeline

logger = structlog.get_logger(__name__)


class SemanticRetriever:
    """语义检索器，基于嵌入相似度进行文档块检索和重排序"""

    def __init__(self, embedding_pipeline: EmbeddingPipeline, top_k: int = 5):
        self._pipeline = embedding_pipeline
        self._top_k = top_k

    async def retrieve(self, query: str, top_k: Optional[int] = None) -> List[RAGChunk]:
        """语义检索，返回与查询最相关的文档块"""
        k = top_k or self._top_k
        query_embedding = self._pipeline._simple_embed(query)
        results = await self._pipeline.search_similar(query_embedding, top_k=k)
        logger.debug("语义检索完成", query=query, result_count=len(results))
        return results

    async def rerank(self, query: str, chunks: List[RAGChunk]) -> List[RAGChunk]:
        """重排序检索结果，基于与查询的相似度重新排序"""
        query_embedding = self._pipeline._simple_embed(query)
        scored = []
        for chunk in chunks:
            if chunk.embedding is not None:
                similarity = self._pipeline._cosine_similarity(query_embedding, chunk.embedding)
            else:
                chunk_embedding = self._pipeline._simple_embed(chunk.content)
                similarity = self._pipeline._cosine_similarity(query_embedding, chunk_embedding)
            scored.append((chunk, similarity))

        scored.sort(key=lambda x: x[1], reverse=True)
        logger.debug("重排序完成", total_chunks=len(scored))
        return [chunk for chunk, _ in scored]
