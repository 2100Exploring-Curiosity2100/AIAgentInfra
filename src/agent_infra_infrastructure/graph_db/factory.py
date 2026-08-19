import structlog

from ..models import GraphDBConfig
from .base import BaseGraphStore
from .memory_store import InMemoryGraphStore
from .nebula_store import NebulaGraphStore
from .neo4j_store import Neo4jGraphStore

logger = structlog.get_logger(__name__)


def create_graph_store(config: GraphDBConfig) -> BaseGraphStore:
    """图存储工厂函数，根据配置创建对应的图存储实例"""

    backend = config.backend.lower()

    if backend == "memory":
        logger.info("创建内存图存储")
        return InMemoryGraphStore()

    elif backend == "neo4j":
        logger.info("创建 Neo4j 图存储", url=config.connection_url, database=config.database)
        return Neo4jGraphStore(config)

    elif backend == "nebula":
        logger.info("创建 NebulaGraph 图存储", url=config.connection_url, space=config.database)
        return NebulaGraphStore(config)

    else:
        raise ValueError(f"未知的图数据库后端: {backend}")
