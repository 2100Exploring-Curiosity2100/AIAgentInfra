from typing import Any, Dict, List, Optional

import structlog

from ..models import VectorDBConfig
from .base import BaseVectorStore, SearchResult

logger = structlog.stdlib.get_logger(__name__)

try:
    from pymilvus import Collection, CollectionSchema, DataType, FieldSchema, connections, utility
    _MILVUS_AVAILABLE = True
except ImportError:
    _MILVUS_AVAILABLE = False


class MilvusVectorStore(BaseVectorStore):
    """Milvus 向量数据库适配器"""

    def __init__(self, config: VectorDBConfig) -> None:
        if not _MILVUS_AVAILABLE:
            raise ImportError("pymilvus 未安装，请运行 pip install pymilvus")

        self.config = config
        self._collection: Any = None
        self._connect()
        self._ensure_collection()

    def _connect(self) -> None:
        """连接到 Milvus"""
        connection_url = self.config.connection_url or "localhost:19530"
        parts = connection_url.replace("http://", "").replace("https://", "").split(":")
        host = parts[0] if parts else "localhost"
        port = int(parts[1]) if len(parts) > 1 else 19530

        connections.connect(
            alias="default",
            host=host,
            port=port,
        )

    def _ensure_collection(self) -> None:
        """确保集合存在"""
        if not _MILVUS_AVAILABLE:
            return

        if utility.has_collection(self.config.collection_name):
            self._collection = Collection(self.config.collection_name)
        else:
            fields = [
                FieldSchema(name="id", dtype=DataType.VARCHAR, is_primary=True, max_length=256),
                FieldSchema(name="vector", dtype=DataType.FLOAT_VECTOR, dim=self.config.dimension),
                FieldSchema(name="metadata", dtype=DataType.JSON),
            ]
            schema = CollectionSchema(fields=fields)
            self._collection = Collection(
                name=self.config.collection_name,
                schema=schema,
            )

    async def upsert(self, id: str, vector: List[float], metadata: Optional[Dict[str, Any]] = None) -> None:
        """插入或更新向量到 Milvus"""
        if self._collection is None:
            return
        self._collection.insert([
            [id],
            [vector],
            [metadata or {}],
        ])

    async def search(self, vector: List[float], top_k: int = 5) -> List[SearchResult]:
        """在 Milvus 中搜索最相似的向量"""
        if self._collection is None:
            return []

        self._collection.load()
        results = self._collection.search(
            data=[vector],
            anns_field="vector",
            param={"metric_type": "COSINE", "params": {"nprobe": 10}},
            limit=top_k,
            output_fields=["metadata"],
        )

        search_results: List[SearchResult] = []
        if results and len(results) > 0:
            for hit in results[0]:
                search_results.append(SearchResult(
                    id=hit.id,
                    score=hit.score,
                    metadata=hit.entity.get("metadata", {}),
                ))
        return search_results

    async def delete(self, ids: List[str]) -> None:
        """从 Milvus 中删除指定 ID 的向量"""
        if self._collection is None:
            return
        self._collection.delete(f'id in {ids}')
