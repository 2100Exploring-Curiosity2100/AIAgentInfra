from typing import Any

import structlog

from .base import BaseGraphStore, GraphEdge, GraphNode

logger = structlog.get_logger(__name__)


class InMemoryGraphStore(BaseGraphStore):
    """内存图存储，使用 dict 保存节点、邻接表保存边，适合测试与轻量场景"""

    def __init__(self) -> None:
        self._nodes: dict[str, GraphNode] = {}
        self._adjacency: dict[str, list[GraphEdge]] = {}

    async def connect(self) -> None:
        """内存实现无需连接"""
        logger.debug("内存图存储已就绪")

    async def close(self) -> None:
        """内存实现无需关闭连接"""
        logger.debug("内存图存储已关闭")

    async def create_node(self, node: GraphNode) -> str:
        """创建或更新节点"""
        self._nodes[node.id] = node
        self._adjacency.setdefault(node.id, [])
        return node.id

    async def create_edge(self, edge: GraphEdge) -> str:
        """创建边（追加到起始节点的邻接表）"""
        self._adjacency.setdefault(edge.source, []).append(edge)
        return f"{edge.source}-{edge.type}->{edge.target}"

    async def get_node(self, node_id: str) -> GraphNode | None:
        """根据 ID 获取节点"""
        return self._nodes.get(node_id)

    async def delete_node(self, node_id: str) -> bool:
        """删除节点及其所有关联边"""
        if node_id not in self._nodes:
            return False
        del self._nodes[node_id]
        self._adjacency.pop(node_id, None)
        for source, edges in self._adjacency.items():
            self._adjacency[source] = [e for e in edges if e.target != node_id]
        return True

    async def query(
        self, statement: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """内存后端不支持原生查询语句，返回空列表"""
        logger.warning("内存图存储不支持原生查询语句", statement=statement)
        return []

    async def find_neighbors(
        self, node_id: str, depth: int = 1, edge_type: str | None = None
    ) -> list[GraphNode]:
        """BFS 查找指定深度内的邻居节点，可按边类型过滤"""
        if node_id not in self._nodes:
            return []

        visited: set[str] = {node_id}
        frontier: list[str] = [node_id]
        neighbors: list[GraphNode] = []

        for _ in range(depth):
            next_frontier: list[str] = []
            for current in frontier:
                for edge in self._adjacency.get(current, []):
                    if edge_type is not None and edge.type != edge_type:
                        continue
                    if edge.target in visited:
                        continue
                    visited.add(edge.target)
                    next_frontier.append(edge.target)
                    target_node = self._nodes.get(edge.target)
                    if target_node is not None:
                        neighbors.append(target_node)
            frontier = next_frontier
            if not frontier:
                break

        return neighbors

    async def upsert_subgraph(self, nodes: list[GraphNode], edges: list[GraphEdge]) -> None:
        """批量插入或更新子图，边按（source, target, type）去重更新"""
        for node in nodes:
            await self.create_node(node)
        for edge in edges:
            existing = self._adjacency.setdefault(edge.source, [])
            self._adjacency[edge.source] = [
                e for e in existing if not (e.target == edge.target and e.type == edge.type)
            ]
            self._adjacency[edge.source].append(edge)
