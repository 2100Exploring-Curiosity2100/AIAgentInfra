from __future__ import annotations

from collections.abc import Callable

import structlog

from agent_infra_infrastructure.graph_db import BaseGraphStore, GraphEdge, GraphNode

from ..memory.base import BaseMemory
from ..models import MemoryItem

logger = structlog.get_logger(__name__)

EntityExtractor = Callable[[MemoryItem], tuple[list[GraphNode], list[GraphEdge]]]


def default_entity_extractor(item: MemoryItem) -> tuple[list[GraphNode], list[GraphEdge]]:
    """默认规则版实体抽取器：记忆条目本身作为memory节点，relationships生成entity节点与边"""
    memory_node = GraphNode(
        id=item.id,
        label="memory",
        properties={
            "content": item.content,
            "session_id": item.metadata.get("session_id", ""),
            "importance": item.importance,
        },
    )
    nodes: list[GraphNode] = [memory_node]
    edges: list[GraphEdge] = []
    for rel in item.relationships:
        target = str(rel.get("target", "")).strip()
        if not target:
            logger.warning("关系缺少target字段，已跳过", item_id=item.id, relation=rel)
            continue
        rel_type = str(rel.get("type", "related_to"))
        nodes.append(GraphNode(id=target, label="entity", properties={"name": target}))
        edges.append(GraphEdge(source=item.id, target=target, type=rel_type))
    return nodes, edges


class GraphMemory(BaseMemory):
    """知识图谱记忆层，基于图存储保存记忆节点与实体关系"""

    def __init__(
        self,
        graph_store: BaseGraphStore,
        entity_extractor: EntityExtractor | None = None,
    ) -> None:
        self._graph_store = graph_store
        self._entity_extractor = entity_extractor or default_entity_extractor
        self._items: dict[str, MemoryItem] = {}
        self._node_ids: set[str] = set()

    async def store(self, key: str, item: MemoryItem) -> None:
        """存储记忆条目：抽取实体与关系后写入图存储"""
        nodes, edges = self._entity_extractor(item)
        await self._graph_store.upsert_subgraph(nodes, edges)
        self._items[key] = item
        self._node_ids.update(node.id for node in nodes)
        logger.debug("图记忆存储成功", key=key, nodes=len(nodes), edges=len(edges))

    async def retrieve(self, key: str) -> MemoryItem | None:
        """按键检索记忆条目"""
        return self._items.get(key)

    async def search(self, query: str, top_k: int = 5) -> list[MemoryItem]:
        """搜索记忆条目（按查询分词做关键词匹配，按importance降序）"""
        query_lower = query.lower()
        tokens = query_lower.split() or [query_lower]
        matched = [
            item
            for item in self._items.values()
            if any(token in item.content.lower() for token in tokens)
        ]
        matched.sort(key=lambda x: x.importance, reverse=True)
        return matched[:top_k]

    async def clear(self) -> None:
        """清空图记忆（删除所有已创建的节点及关联边）"""
        for node_id in self._node_ids:
            await self._graph_store.delete_node(node_id)
        self._node_ids.clear()
        self._items.clear()
        logger.info("图记忆已清空")

    async def delete(self, key: str) -> bool:
        """删除单个记忆条目及其图节点"""
        item = self._items.pop(key, None)
        if item is None:
            return False
        await self._graph_store.delete_node(key)
        self._node_ids.discard(key)
        return True

    async def find_related(self, entity_id: str, depth: int = 1) -> list[GraphNode]:
        """查找与指定实体相关的节点（委托图存储的邻居查询）"""
        return await self._graph_store.find_neighbors(entity_id, depth=depth)
