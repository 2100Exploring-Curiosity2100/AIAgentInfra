import asyncio
import json
from typing import Any

import structlog

from ..models import GraphDBConfig
from .base import BaseGraphStore, GraphEdge, GraphNode

logger = structlog.get_logger(__name__)

try:
    from nebula3.Config import SessionPoolConfig
    from nebula3.gclient.net.SessionPool import SessionPool
except ImportError:
    SessionPool = None  # type: ignore[assignment, misc]
    SessionPoolConfig = None  # type: ignore[assignment, misc]


def _safe_identifier(name: str) -> str:
    """校验标签/边类型/属性名合法性（反引号包裹的标识符不能再含反引号，需防注入）"""
    if not name or "`" in name:
        raise ValueError(f"非法的图标识符: {name}")
    return name


def _format_value(value: Any) -> str:
    """将 Python 值格式化为 nGQL 字面量"""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    escaped = json.dumps(value, ensure_ascii=False).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


class NebulaGraphStore(BaseGraphStore):
    """NebulaGraph 图数据库适配器，nebula3 SDK 为同步实现，使用 asyncio.to_thread 包装"""

    def __init__(self, config: GraphDBConfig) -> None:
        if SessionPool is None:
            raise RuntimeError("需要安装 nebula3 驱动: pip install agent-infra[graph]")
        self.config = config
        self._pool: Any = None

    async def connect(self) -> None:
        """建立 NebulaGraph 会话池（space 名来自 GraphDBConfig.database）"""
        url = self.config.connection_url or "127.0.0.1:9669"
        host, _, port = url.rpartition(":")
        addresses = [(host or "127.0.0.1", int(port))]

        def _init_pool() -> Any:
            pool_config = SessionPoolConfig()
            pool_config.max_size = self.config.pool_size
            pool = SessionPool(
                self.config.username or "root",
                self.config.password or "",
                self.config.database,
                addresses,
            )
            pool.init(pool_config)
            return pool

        self._pool = await asyncio.to_thread(_init_pool)
        logger.info("NebulaGraph 连接已建立", url=url, space=self.config.database)

    async def close(self) -> None:
        """关闭 NebulaGraph 会话池"""
        if self._pool is not None:
            await asyncio.to_thread(self._pool.close)
            self._pool = None
            logger.info("NebulaGraph 连接已关闭")

    async def _execute(self, statement: str) -> Any:
        """在线程池中执行 nGQL 语句，执行失败时抛出 RuntimeError"""
        if self._pool is None:
            await self.connect()
        result = await asyncio.to_thread(self._pool.execute, statement)
        if result is not None and hasattr(result, "is_succeeded") and not result.is_succeeded():
            error = result.error_msg() if hasattr(result, "error_msg") else "未知错误"
            logger.error("nGQL 执行失败", statement=statement, error=error)
            raise RuntimeError(f"nGQL 执行失败: {error}")
        return result

    async def create_node(self, node: GraphNode) -> str:
        """INSERT VERTEX 创建节点"""
        label = _safe_identifier(node.label)
        keys = ", ".join(f"`{_safe_identifier(k)}`" for k in node.properties)
        values = ", ".join(_format_value(v) for v in node.properties.values())
        statement = (
            f"INSERT VERTEX `{label}`({keys}) VALUES {_format_value(node.id)}:({values})"
        )
        await self._execute(statement)
        return node.id

    async def create_edge(self, edge: GraphEdge) -> str:
        """INSERT EDGE 创建边"""
        edge_type = _safe_identifier(edge.type)
        keys = ", ".join(f"`{_safe_identifier(k)}`" for k in edge.properties)
        values = ", ".join(_format_value(v) for v in edge.properties.values())
        statement = (
            f"INSERT EDGE `{edge_type}`({keys}) VALUES "
            f"{_format_value(edge.source)}->{_format_value(edge.target)}:({values})"
        )
        await self._execute(statement)
        return f"{edge.source}-{edge.type}->{edge.target}"

    async def get_node(self, node_id: str) -> GraphNode | None:
        """FETCH PROP 查询单个节点"""
        statement = f"FETCH PROP ON * {_format_value(node_id)} YIELD vertex AS v"
        result = await self._execute(statement)
        rows = self._result_to_dicts(result)
        if not rows:
            return None
        vertex = rows[0].get("v")
        label = ""
        properties: dict[str, Any] = {}
        if vertex is not None and hasattr(vertex, "tags"):
            tags = vertex.tags()
            if tags:
                label = tags[0]
                properties = {
                    k: (v.cast() if hasattr(v, "cast") else v)
                    for k, v in vertex.properties(label).items()
                }
        return GraphNode(id=node_id, label=label, properties=properties)

    async def delete_node(self, node_id: str) -> bool:
        """DELETE VERTEX 删除节点及关联边"""
        statement = f"DELETE VERTEX {_format_value(node_id)} WITH EDGE"
        await self._execute(statement)
        return True

    async def query(
        self, statement: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """执行 nGQL 语句并返回记录列表（nGQL 不支持参数绑定，params 仅做字符串替换）"""
        if params:
            for key, value in params.items():
                statement = statement.replace(f"${key}", _format_value(value))
        result = await self._execute(statement)
        return self._result_to_dicts(result)

    async def find_neighbors(
        self, node_id: str, depth: int = 1, edge_type: str | None = None
    ) -> list[GraphNode]:
        """GO FROM ... OVER ... 查询指定深度内的邻居节点"""
        if depth < 1:
            return []
        over = f"`{_safe_identifier(edge_type)}`" if edge_type else "*"
        statement = (
            f"GO 1 TO {int(depth)} STEPS FROM {_format_value(node_id)} OVER {over} "
            "YIELD DISTINCT id($$) AS id, tags($$) AS labels, properties($$) AS props"
        )
        result = await self._execute(statement)
        rows = self._result_to_dicts(result)
        neighbors: list[GraphNode] = []
        for row in rows:
            labels = row.get("labels") or []
            neighbors.append(
                GraphNode(
                    id=str(row.get("id", "")),
                    label=str(labels[0]) if labels else "",
                    properties=dict(row.get("props") or {}),
                )
            )
        return neighbors

    async def upsert_subgraph(self, nodes: list[GraphNode], edges: list[GraphEdge]) -> None:
        """批量插入子图节点与边"""
        for node in nodes:
            await self.create_node(node)
        for edge in edges:
            await self.create_edge(edge)
        logger.info("NebulaGraph 子图已写入", node_count=len(nodes), edge_count=len(edges))

    @staticmethod
    def _result_to_dicts(result: Any) -> list[dict[str, Any]]:
        """将 nebula3 ResultSet 转换为字典列表"""
        if result is None or not hasattr(result, "keys"):
            return []
        keys = result.keys()
        rows: list[dict[str, Any]] = []
        for i in range(result.row_size()):
            row_values = result.row_values(i)
            record: dict[str, Any] = {}
            for key, value in zip(keys, row_values):
                record[key] = value.cast() if hasattr(value, "cast") else value
            rows.append(record)
        return rows
