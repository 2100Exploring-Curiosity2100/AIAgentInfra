from typing import Any, Dict, List, Optional

import structlog

from ..models import VectorDBConfig
from .base import BaseVectorStore, SearchResult

logger = structlog.stdlib.get_logger(__name__)

try:
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, PointStruct, VectorParams
    _QDRANT_AVAILABLE = True
except ImportError:
    _QDRANT_AVAILABLE = False


class QdrantVectorStore(BaseVectorStore):
    """Qdrant 向量数据库适配器"""

    def __init__(self, config: VectorDBConfig) -> None:
        if not _QDRANT_AVAILABLE:
            raise ImportError("qdrant_client 未安装，请运行 pip install qdrant-client")

        self.config = config
        client_kwargs: Dict[str, Any] = {}
        if config.connection_url:
            client_kwargs["url"] = config.connection_url
        self._client = QdrantClient(**client_kwargs)
        self._ensure_collection()

    def _ensure_collection(self) -> None:
        """确保集合存在"""
        if not _QDRANT_AVAILABLE:
            return

        collections = self._client.get_collections().collections
        names = [c.name for c in collections]
        if self.config.collection_name not in names:
            self._client.create_collection(
                collection_name=self.config.collection_name,
                vectors_config=VectorParams(
                    size=self.config.dimension,
                    distance=Distance.COSINE,
                ),
            )

    async def upsert(self, id: str, vector: List[float], metadata: Optional[Dict[str, Any]] = None) -> None:
        """插入或更新向量到 Qdrant"""
        self._client.upsert(
            collection_name=self.config.collection_name,
            points=[
                PointStruct(
                    id=id,
                    vector=vector,
                    payload=metadata or {},
                )
            ],
        )

    async def search(self, vector: List[float], top_k: int = 5) -> List[SearchResult]:
        """在 Qdrant 中搜索最相似的向量"""
        results = self._client.search(
            collection_name=self.config.collection_name,
            query_vector=vector,
            limit=top_k,
        )
        return [
            SearchResult(
                id=str(hit.id),
                score=hit.score,
                metadata=hit.payload or {},
            )
            for hit in results
        ]

    async def delete(self, ids: List[str]) -> None:
        """从 Qdrant 中删除指定 ID 的向量"""
        from qdrant_client.models import PointIdsList
        self._client.delete(
            collection_name=self.config.collection_name,
            points_selector=PointIdsList(points=ids),
        )
