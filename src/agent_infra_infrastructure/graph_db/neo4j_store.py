import re
from typing import Any

import structlog

from ..models import GraphDBConfig
from .base import BaseGraphStore, GraphEdge, GraphNode

logger = structlog.get_logger(__name__)

try:
    from neo4j import AsyncGraphDatabase
except ImportError:
    AsyncGraphDatabase = None  # type: ignore[assignment]

_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _safe_identifier(name: str) -> str:
    """校验标签/边类型合法性（Cypher 标识符无法参数化，需防注入）"""
    if not _IDENTIFIER_PATTERN.match(name):
        raise ValueError(f"非法的图标识符: {name}")
    return name


class Neo4jGraphStore(BaseGraphStore):
    """Neo4j 图数据库适配器，基于官方 neo4j 异步驱动与 Cypher 实现"""

    def __init__(self, config: GraphDBConfig) -> None:
        if AsyncGraphDatabase is None:
            raise RuntimeError("需要安装 neo4j 驱动: pip install agent-infra[graph]")
        self.config = config
        self._driver: Any = None

    async def connect(self) -> None:
        """建立 Neo4j 连接（连接参数来自 GraphDBConfig）"""
        auth = None
        if self.config.username is not None:
            auth = (self.config.username, self.config.password or "")
        self._driver = AsyncGraphDatabase.driver(
            self.config.connection_url or "bolt://localhost:7687",
            auth=auth,
            max_connection_pool_size=self.config.pool_size,
        )
        logger.info("Neo4j 连接已建立", url=self.config.connection_url,
                    database=self.config.database)

    async def close(self) -> None:
        """关闭 Neo4j 连接"""
        if self._driver is not None:
            await self._driver.close()
            self._driver = None
            logger.info("Neo4j 连接已关闭")

    async def create_node(self, node: GraphNode) -> str:
        """MERGE 方式创建或更新节点"""
        label = _safe_identifier(node.label)
        statement = f"MERGE (n:{label} {{id: $id}}) SET n += $props RETURN n.id AS id"
        await self.query(statement, {"id": node.id, "props": node.properties})
        return node.id

    async def create_edge(self, edge: GraphEdge) -> str:
        """MERGE 方式创建边"""
        edge_type = _safe_identifier(edge.type)
        statement = (
            "MATCH (s {id: $source}), (t {id: $target}) "
            f"MERGE (s)-[r:{edge_type}]->(t) SET r += $props RETURN type(r) AS type"
        )
        await self.query(
            statement,
            {"source": edge.source, "target": edge.target, "props": edge.properties},
        )
        return f"{edge.source}-{edge.type}->{edge.target}"

    async def get_node(self, node_id: str) -> GraphNode | None:
        """MATCH 查询单个节点"""
        statement = (
            "MATCH (n {id: $id}) "
            "RETURN n.id AS id, labels(n) AS labels, properties(n) AS props"
        )
        records = await self.query(statement, {"id": node_id})
        if not records:
            return None
        record = records[0]
        labels = record.get("labels") or []
        props = dict(record.get("props") or {})
        props.pop("id", None)
        return GraphNode(id=record["id"], label=labels[0] if labels else "", properties=props)

    async def delete_node(self, node_id: str) -> bool:
        """DETACH DELETE 删除节点及其关联边"""
        statement = (
            "MATCH (n {id: $id}) WITH n, count(n) AS cnt DETACH DELETE n RETURN cnt"
        )
        records = await self.query(statement, {"id": node_id})
        return bool(records) and records[0].get("cnt", 0) > 0

    async def query(
        self, statement: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """执行 Cypher 语句并返回记录列表"""
        if self._driver is None:
            await self.connect()
        async with self._driver.session(database=self.config.database) as session:
            result = await session.run(statement, params or {})
            return [dict(record) async for record in result]

    async def find_neighbors(
        self, node_id: str, depth: int = 1, edge_type: str | None = None
    ) -> list[GraphNode]:
        """可变深度关系模式查询邻居节点"""
        if depth < 1:
            return []
        rel_pattern = f":{_safe_identifier(edge_type)}" if edge_type else ""
        statement = (
            f"MATCH (s {{id: $id}})-[{rel_pattern}*1..{int(depth)}]->(n) "
            "WHERE n.id <> $id "
            "RETURN DISTINCT n.id AS id, labels(n) AS labels, properties(n) AS props"
        )
        records = await self.query(statement, {"id": node_id})
        neighbors: list[GraphNode] = []
        for record in records:
            labels = record.get("labels") or []
            props = dict(record.get("props") or {})
            props.pop("id", None)
            neighbors.append(
                GraphNode(id=record["id"], label=labels[0] if labels else "", properties=props)
            )
        return neighbors

    async def upsert_subgraph(self, nodes: list[GraphNode], edges: list[GraphEdge]) -> None:
        """批量 MERGE 节点与边"""
        for node in nodes:
            await self.create_node(node)
        for edge in edges:
            await self.create_edge(edge)
        logger.info("Neo4j 子图已写入", node_count=len(nodes), edge_count=len(edges))
