from abc import ABC, abstractmethod
from typing import List

from ..models import RAGChunk, RAGDocument


class BaseRAGEngine(ABC):
    """RAG引擎基类"""

    @abstractmethod
    async def index(self, documents: List[RAGDocument]) -> None:
        """索引文档"""
        ...

    @abstractmethod
    async def retrieve(self, query: str, top_k: int = 5) -> List[RAGChunk]:
        """检索相关文档块"""
        ...

    @abstractmethod
    async def augment(self, query: str, context: List[RAGChunk]) -> str:
        """增强查询，将检索结果注入上下文"""
        ...
