from typing import Any, Dict, List, Optional

import structlog

from ..models import VectorDBConfig
from .base import BaseVectorStore, SearchResult

logger = structlog.stdlib.get_logger(__name__)

try:
    from elasticsearch import AsyncElasticsearch
    _ES_AVAILABLE = True
except ImportError:
    _ES_AVAILABLE = False


class ElasticsearchVectorStore(BaseVectorStore):
    """Elasticsearch 向量数据库适配器"""

    def __init__(self, config: VectorDBConfig) -> None:
        if not _ES_AVAILABLE:
            raise ImportError("elasticsearch 未安装，请运行 pip install elasticsearch")

        self.config = config
        client_kwargs: Dict[str, Any] = {}
        if config.connection_url:
            client_kwargs["hosts"] = [config.connection_url]
        self._client = AsyncElasticsearch(**client_kwargs)
        self._index_name = config.collection_name

    async def _ensure_index(self) -> None:
        """确保索引存在"""
        if not _ES_AVAILABLE:
            return

        exists = await self._client.indices.exists(index=self._index_name)
        if not exists:
            mapping = {
                "mappings": {
                    "properties": {
                        "vector": {
                            "type": "dense_vector",
                            "dims": self.config.dimension,
                            "index": True,
                            "similarity": "cosine",
                        },
                        "metadata": {"type": "object"},
                    }
                }
            }
            await self._client.indices.create(index=self._index_name, body=mapping)

    async def upsert(self, id: str, vector: List[float], metadata: Optional[Dict[str, Any]] = None) -> None:
        """插入或更新向量到 Elasticsearch"""
        await self._ensure_index()
        doc = {
            "vector": vector,
            "metadata": metadata or {},
        }
        await self._client.index(
            index=self._index_name,
            id=id,
            body=doc,
        )

    async def search(self, vector: List[float], top_k: int = 5) -> List[SearchResult]:
        """在 Elasticsearch 中搜索最相似的向量"""
        await self._ensure_index()
        query = {
            "size": top_k,
            "query": {
                "script_score": {
                    "query": {"match_all": {}},
                    "script": {
                        "source": "cosineSimilarity(params.query_vector, 'vector') + 1.0",
                        "params": {"query_vector": vector},
                    },
                }
            },
        }
        response = await self._client.search(index=self._index_name, body=query)

        results: List[SearchResult] = []
        for hit in response["hits"]["hits"]:
            results.append(SearchResult(
                id=hit["_id"],
                score=hit["_score"] - 1.0 if hit["_score"] else 0.0,
                metadata=hit["_source"].get("metadata", {}),
            ))
        return results

    async def delete(self, ids: List[str]) -> None:
        """从 Elasticsearch 中删除指定 ID 的向量"""
        for doc_id in ids:
            await self._client.delete(index=self._index_name, id=doc_id)
