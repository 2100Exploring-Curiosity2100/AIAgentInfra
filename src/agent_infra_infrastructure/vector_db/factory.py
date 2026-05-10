from typing import Optional

import structlog

from ..models import VectorDBConfig
from .base import BaseVectorStore
from .memory import InMemoryVectorStore
from .qdrant_store import QdrantVectorStore
from .milvus_store import MilvusVectorStore
from .elasticsearch_store import ElasticsearchVectorStore

logger = structlog.stdlib.get_logger(__name__)


def create_vector_store(config: VectorDBConfig) -> BaseVectorStore:
    """向量存储工厂函数，根据配置创建对应的向量存储实例"""

    backend = config.backend.lower()

    if backend == "memory":
        logger.info("创建内存向量存储", dimension=config.dimension)
        return InMemoryVectorStore(dimension=config.dimension)

    elif backend == "qdrant":
        try:
            logger.info("创建 Qdrant 向量存储", url=config.connection_url)
            return QdrantVectorStore(config)
        except ImportError:
            logger.warning("qdrant_client 未安装，回退到内存向量存储")
            return InMemoryVectorStore(dimension=config.dimension)

    elif backend == "milvus":
        try:
            logger.info("创建 Milvus 向量存储", url=config.connection_url)
            return MilvusVectorStore(config)
        except ImportError:
            logger.warning("pymilvus 未安装，回退到内存向量存储")
            return InMemoryVectorStore(dimension=config.dimension)

    elif backend == "elasticsearch":
        try:
            logger.info("创建 Elasticsearch 向量存储", url=config.connection_url)
            return ElasticsearchVectorStore(config)
        except ImportError:
            logger.warning("elasticsearch 未安装，回退到内存向量存储")
            return InMemoryVectorStore(dimension=config.dimension)

    else:
        logger.warning("未知的向量数据库后端，回退到内存向量存储", backend=backend)
        return InMemoryVectorStore(dimension=config.dimension)
