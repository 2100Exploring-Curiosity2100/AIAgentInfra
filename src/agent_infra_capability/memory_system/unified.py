from __future__ import annotations

import structlog

from agent_infra_infrastructure.graph_db import BaseGraphStore

from ..memory.base import BaseMemory
from ..memory.episodic import EpisodicMemory
from ..memory.semantic import SemanticMemory
from ..memory.short_term import ShortTermMemory
from ..models import MemoryItem, MemoryType
from .consolidation import ConsolidationPolicy, MemoryConsolidator
from .graph_memory import GraphMemory
from .router import MemoryRouter, QueryKind

logger = structlog.get_logger(__name__)


class UnifiedMemorySystem:
    """统一记忆系统门面：聚合短期/情景/语义/图谱四层记忆，
    提供智能路由、分类检索、记忆整合（提升/衰减/遗忘）能力"""

    def __init__(
        self,
        short_term_max_items: int = 1000,
        episodic_ttl: int = 3600,
        semantic_top_k: int = 5,
        redis_url: str | None = None,
        vector_store_url: str | None = None,
        graph_store: BaseGraphStore | None = None,
        policy: ConsolidationPolicy | None = None,
    ):
        self._short_term = ShortTermMemory(max_items=short_term_max_items)
        self._episodic = EpisodicMemory(ttl=episodic_ttl, redis_url=redis_url)
        self._semantic = SemanticMemory(top_k=semantic_top_k, vector_store_url=vector_store_url)
        self._graph: GraphMemory | None = (
            GraphMemory(graph_store) if graph_store is not None else None
        )
        self._layers: dict[MemoryType, BaseMemory] = {
            MemoryType.SHORT_TERM: self._short_term,
            MemoryType.EPISODIC: self._episodic,
            MemoryType.SEMANTIC: self._semantic,
        }
        if self._graph is not None:
            self._layers[MemoryType.GRAPH] = self._graph
        self._router = MemoryRouter()
        self._consolidator = MemoryConsolidator(policy)
        self._access_counts: dict[str, int] = {}
        logger.info(
            "统一记忆系统初始化完成",
            short_term_max_items=short_term_max_items,
            episodic_ttl=episodic_ttl,
            graph_enabled=self._graph is not None,
        )

    @property
    def router(self) -> MemoryRouter:
        """记忆路由器实例"""
        return self._router

    @property
    def graph(self) -> GraphMemory | None:
        """图记忆层实例（未配置图存储时为None）"""
        return self._graph

    async def store(self, item: MemoryItem) -> None:
        """存储记忆条目，经路由器决定目标层；GRAPH类型无图层时降级到短期记忆"""
        target = self._router.route(item)
        if target == MemoryType.GRAPH and self._graph is None:
            logger.warning("图记忆层未配置，GRAPH类型降级为短期记忆", item_id=item.id)
            target = MemoryType.SHORT_TERM
        layer = self._layers[target]
        await layer.store(key=item.id, item=item)
        logger.debug("统一记忆存储成功", item_id=item.id, layer=target.value)

    async def retrieve(self, query: str, top_k: int = 5) -> list[MemoryItem]:
        """检索记忆：RELATIONAL查询优先查图层，其余聚合各层按时间戳排序取top_k"""
        kind = self._router.classify(query)
        results: list[MemoryItem] = []

        if kind == QueryKind.RELATIONAL and self._graph is not None:
            results = await self._graph.search(query, top_k=top_k)

        if not results:
            for memory_type, layer in self._layers.items():
                try:
                    layer_results = await layer.search(query, top_k=top_k)
                    results.extend(layer_results)
                except Exception as e:
                    logger.warning("记忆层检索失败", layer=memory_type.value, error=str(e))
            results.sort(key=lambda x: x.timestamp, reverse=True)
            results = results[:top_k]

        for item in results:
            self._access_counts[item.id] = self._access_counts.get(item.id, 0) + 1
        logger.debug("统一记忆检索完成", query_kind=kind.value, count=len(results))
        return results

    async def get_context(self, session_id: str) -> dict[str, list[MemoryItem]]:
        """按会话ID构建上下文，从各记忆层分别获取"""
        context: dict[str, list[MemoryItem]] = {}
        for memory_type, layer in self._layers.items():
            try:
                context[memory_type.value] = await layer.search(session_id, top_k=10)
            except Exception as e:
                logger.warning("获取上下文失败", layer=memory_type.value, error=str(e))
                context[memory_type.value] = []
        return context

    async def consolidate(self) -> dict[str, int]:
        """对短期层全部条目执行整合：promote条目移动到目标层，forget条目删除"""
        items = list(self._short_term._store.values())
        buckets = self._consolidator.consolidate(items, self._access_counts)

        for item in buckets["promote"]:
            self._short_term._store.pop(item.id, None)
            target_layer = self._layers[item.memory_type]
            await target_layer.store(key=item.id, item=item)

        for item in buckets["forget"]:
            self._short_term._store.pop(item.id, None)
            self._access_counts.pop(item.id, None)

        stats = {
            "promote": len(buckets["promote"]),
            "keep": len(buckets["keep"]),
            "forget": len(buckets["forget"]),
        }
        logger.info("记忆整合完成", **stats)
        return stats

    async def forget(self, item_id: str) -> bool:
        """从所有记忆层删除指定条目"""
        removed = False
        if self._short_term._store.pop(item_id, None) is not None:
            removed = True
        if self._episodic._fallback_store.pop(item_id, None) is not None:
            removed = True
        if self._semantic._store.pop(item_id, None) is not None:
            self._semantic._embeddings.pop(item_id, None)
            removed = True
        if self._graph is not None and await self._graph.delete(item_id):
            removed = True
        self._access_counts.pop(item_id, None)
        if removed:
            logger.debug("记忆已遗忘", item_id=item_id)
        return removed

    async def clear_all(self) -> None:
        """清空所有记忆层与访问统计"""
        for memory_type, layer in self._layers.items():
            try:
                await layer.clear()
            except Exception as e:
                logger.warning("清空记忆层失败", layer=memory_type.value, error=str(e))
        self._access_counts.clear()
        logger.info("统一记忆系统已全部清空")
