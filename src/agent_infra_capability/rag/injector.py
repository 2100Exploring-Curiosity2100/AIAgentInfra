from typing import List

import structlog

from ..models import RAGChunk

logger = structlog.get_logger(__name__)


class ContextInjector:
    """上下文注入器，将检索到的文档块格式化为提示上下文"""

    def inject_context(self, query: str, retrieved_chunks: List[RAGChunk]) -> str:
        """将检索到的文档块格式化为上下文，注入到查询中"""
        if not retrieved_chunks:
            return query

        context_parts = []
        for i, chunk in enumerate(retrieved_chunks, 1):
            source = chunk.metadata.get("source", "未知来源")
            context_parts.append(f"[{i}] 来源: {source}\n{chunk.content}")

        context_text = "\n\n".join(context_parts)
        result = f"参考上下文:\n{context_text}\n\n问题: {query}"
        logger.debug("上下文注入完成", chunk_count=len(retrieved_chunks))
        return result

    def format_chunks(self, chunks: List[RAGChunk], separator: str = "\n---\n") -> str:
        """将文档块格式化为纯文本"""
        return separator.join(chunk.content for chunk in chunks)
