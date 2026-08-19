from abc import ABC, abstractmethod

from ..models import RAGChunk, RAGDocument


class BaseRAGEngine(ABC):
    """RAG引擎基类"""

    @abstractmethod
    async def index(self, documents: list[RAGDocument]) -> None:
        """索引文档"""
        ...

    @abstractmethod
    async def retrieve(self, query: str, top_k: int = 5) -> list[RAGChunk]:
        """检索相关文档块"""
        ...

    @abstractmethod
    async def augment(self, query: str, context: list[RAGChunk]) -> str:
        """增强查询，将检索结果注入上下文"""
        ...
