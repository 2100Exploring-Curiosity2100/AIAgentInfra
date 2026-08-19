from datetime import datetime, timezone
from uuid import uuid4

import structlog.testing

from agent_infra_capability.memory_system import (
    ConsolidationPolicy,
    GraphMemory,
    MemoryConsolidator,
    MemoryRouter,
    QueryKind,
    UnifiedMemorySystem,
)
from agent_infra_capability.models import MemoryItem, MemoryType
from agent_infra_infrastructure.graph_db import InMemoryGraphStore


def _unrouted_item(**overrides) -> MemoryItem:
    """构造未设置memory_type的记忆条目（用于测试route启发式）"""
    values = {
        "id": str(uuid4()),
        "content": "默认内容",
        "metadata": {},
        "timestamp": datetime.now(timezone.utc),
        "relationships": [],
        "importance": 0.5,
    }
    values.update(overrides)
    return MemoryItem.model_construct(**values)


class TestMemoryItemNewFields:
    def test_old_style_construction_still_works(self):
        item = MemoryItem(content="旧式构造", memory_type=MemoryType.SHORT_TERM)
        assert item.content == "旧式构造"
        assert item.relationships == []
        assert item.importance == 0.5

    def test_new_fields(self):
        item = MemoryItem(
            content="新字段",
            memory_type=MemoryType.GRAPH,
            relationships=[{"target": "python", "type": "uses"}],
            importance=0.9,
        )
        assert item.memory_type == MemoryType.GRAPH
        assert item.relationships[0]["target"] == "python"
        assert item.importance == 0.9

    def test_graph_memory_type_value(self):
        assert MemoryType.GRAPH == "graph"


class TestGraphMemory:
    async def test_store_and_find_related(self):
        store = InMemoryGraphStore()
        memory = GraphMemory(graph_store=store)
        item = MemoryItem(
            content="项目使用Python和FastAPI",
            memory_type=MemoryType.GRAPH,
            metadata={"session_id": "s1"},
            relationships=[
                {"target": "python", "type": "uses"},
                {"target": "fastapi", "type": "uses"},
            ],
            importance=0.8,
        )
        await memory.store(key=item.id, item=item)

        related = await memory.find_related(item.id, depth=1)
        assert {node.id for node in related} == {"python", "fastapi"}
        assert all(node.label == "entity" for node in related)

        memory_node = await store.get_node(item.id)
        assert memory_node is not None
        assert memory_node.label == "memory"
        assert memory_node.properties["session_id"] == "s1"
        assert memory_node.properties["importance"] == 0.8

    async def test_retrieve_and_search(self):
        memory = GraphMemory(graph_store=InMemoryGraphStore())
        item = MemoryItem(content="知识图谱记忆", memory_type=MemoryType.GRAPH)
        await memory.store(key=item.id, item=item)

        assert await memory.retrieve(item.id) == item
        assert await memory.retrieve("missing") is None
        results = await memory.search("图谱", top_k=5)
        assert len(results) == 1
        assert results[0].id == item.id

    async def test_clear_removes_nodes(self):
        store = InMemoryGraphStore()
        memory = GraphMemory(graph_store=store)
        item = MemoryItem(
            content="待清空",
            memory_type=MemoryType.GRAPH,
            relationships=[{"target": "entity-1", "type": "related_to"}],
        )
        await memory.store(key=item.id, item=item)
        await memory.clear()

        assert await store.get_node(item.id) is None
        assert await store.get_node("entity-1") is None
        assert await memory.search("待清空") == []


class TestMemoryRouter:
    def test_classify_relational(self):
        router = MemoryRouter()
        assert router.classify("查询A和B的关系") == QueryKind.RELATIONAL
        assert router.classify("what is related to python") == QueryKind.RELATIONAL

    def test_classify_keyword(self):
        router = MemoryRouter()
        assert router.classify("python 教程") == QueryKind.KEYWORD

    def test_classify_semantic(self):
        router = MemoryRouter()
        assert router.classify("how does the memory system work here") == QueryKind.SEMANTIC

    def test_route_explicit_memory_type(self):
        router = MemoryRouter()
        item = MemoryItem(content="显式类型", memory_type=MemoryType.EPISODIC, importance=0.95)
        assert router.route(item) == MemoryType.EPISODIC

    def test_route_heuristic_high_importance(self):
        router = MemoryRouter()
        assert router.route(_unrouted_item(importance=0.9)) == MemoryType.SEMANTIC

    def test_route_heuristic_relationships(self):
        router = MemoryRouter()
        item = _unrouted_item(relationships=[{"target": "x", "type": "related_to"}])
        assert router.route(item) == MemoryType.GRAPH

    def test_route_heuristic_default_short_term(self):
        router = MemoryRouter()
        assert router.route(_unrouted_item()) == MemoryType.SHORT_TERM


class TestMemoryConsolidator:
    def test_promote_by_importance(self):
        consolidator = MemoryConsolidator(ConsolidationPolicy())
        item = MemoryItem(content="高重要性", memory_type=MemoryType.SHORT_TERM, importance=0.8)
        result = consolidator.consolidate([item], access_counts={})
        assert result["promote"] == [item]
        assert item.memory_type == MemoryType.EPISODIC
        assert abs(item.importance - 0.72) < 1e-9

    def test_promote_by_access_count(self):
        consolidator = MemoryConsolidator(ConsolidationPolicy())
        item = MemoryItem(content="高频访问", memory_type=MemoryType.EPISODIC, importance=0.3)
        result = consolidator.consolidate([item], access_counts={item.id: 3})
        assert result["promote"] == [item]
        assert item.memory_type == MemoryType.SEMANTIC

    def test_semantic_not_promoted(self):
        consolidator = MemoryConsolidator(ConsolidationPolicy())
        item = MemoryItem(content="语义层", memory_type=MemoryType.SEMANTIC, importance=0.9)
        result = consolidator.consolidate([item], access_counts={item.id: 10})
        assert result["promote"] == []
        assert result["keep"] == [item]
        assert item.memory_type == MemoryType.SEMANTIC

    def test_decay_and_forget(self):
        consolidator = MemoryConsolidator(ConsolidationPolicy())
        low = MemoryItem(content="低重要性", memory_type=MemoryType.SHORT_TERM, importance=0.05)
        mid = MemoryItem(content="中重要性", memory_type=MemoryType.SHORT_TERM, importance=0.5)
        result = consolidator.consolidate([low, mid], access_counts={})
        assert result["forget"] == [low]
        assert result["keep"] == [mid]
        assert abs(mid.importance - 0.45) < 1e-9

    def test_default_policy(self):
        consolidator = MemoryConsolidator()
        assert consolidator.policy.promote_access_threshold == 3
        assert consolidator.policy.forget_threshold == 0.1


class TestUnifiedMemorySystem:
    async def test_store_routes_to_layers(self):
        system = UnifiedMemorySystem(graph_store=InMemoryGraphStore())
        short = MemoryItem(content="短期记忆条目", memory_type=MemoryType.SHORT_TERM)
        graph = MemoryItem(
            content="图谱记忆条目",
            memory_type=MemoryType.GRAPH,
            relationships=[{"target": "neo4j", "type": "uses"}],
        )
        await system.store(short)
        await system.store(graph)

        assert await system._short_term.retrieve(short.id) == short
        assert system.graph is not None
        assert await system.graph.retrieve(graph.id) == graph
        related = await system.graph.find_related(graph.id)
        assert [node.id for node in related] == ["neo4j"]

    async def test_retrieve_keyword_semantic_relational(self):
        system = UnifiedMemorySystem(graph_store=InMemoryGraphStore())
        await system.store(
            MemoryItem(content="alpha 关键词记录", memory_type=MemoryType.SHORT_TERM)
        )
        await system.store(
            MemoryItem(content="语义检索长文本记录", memory_type=MemoryType.SEMANTIC)
        )
        await system.store(
            MemoryItem(
                content="graphitem 与 neo4j 的关联记录",
                memory_type=MemoryType.GRAPH,
                relationships=[{"target": "neo4j", "type": "related_to"}],
            )
        )

        keyword_results = await system.retrieve("alpha")
        assert any("alpha" in item.content for item in keyword_results)

        semantic_results = await system.retrieve("please describe how 语义检索 works in detail")
        assert semantic_results

        relational_results = await system.retrieve("graphitem related")
        assert any("graphitem" in item.content for item in relational_results)

    async def test_get_context(self):
        system = UnifiedMemorySystem()
        await system.store(
            MemoryItem(content="session-42 的短期对话", memory_type=MemoryType.SHORT_TERM)
        )
        await system.store(
            MemoryItem(content="session-42 的情景片段", memory_type=MemoryType.EPISODIC)
        )
        context = await system.get_context("session-42")
        assert len(context["short_term"]) == 1
        assert len(context["episodic"]) == 1
        assert context["semantic"] == []

    async def test_consolidate_moves_items(self):
        system = UnifiedMemorySystem()
        promote_item = MemoryItem(
            content="promoteitem 重要记忆", memory_type=MemoryType.SHORT_TERM, importance=0.9
        )
        accessed_item = MemoryItem(
            content="accesseditem 常用记忆", memory_type=MemoryType.SHORT_TERM, importance=0.3
        )
        forget_item = MemoryItem(
            content="forgetitem 琐碎记忆", memory_type=MemoryType.SHORT_TERM, importance=0.05
        )
        keep_item = MemoryItem(
            content="keepitem 普通记忆", memory_type=MemoryType.SHORT_TERM, importance=0.5
        )
        for item in (promote_item, accessed_item, forget_item, keep_item):
            await system.store(item)

        for _ in range(3):
            await system.retrieve("accesseditem")

        stats = await system.consolidate()
        assert stats == {"promote": 2, "keep": 1, "forget": 1}

        assert promote_item.memory_type == MemoryType.EPISODIC
        assert accessed_item.memory_type == MemoryType.EPISODIC
        assert await system._short_term.retrieve(promote_item.id) is None
        assert await system._short_term.retrieve(forget_item.id) is None
        assert await system._short_term.retrieve(keep_item.id) == keep_item
        assert await system._episodic.retrieve(promote_item.id) == promote_item
        assert await system._episodic.retrieve(accessed_item.id) == accessed_item

    async def test_graph_item_downgrade_without_graph_layer(self):
        system = UnifiedMemorySystem()
        item = MemoryItem(
            content="无图层的图谱条目",
            memory_type=MemoryType.GRAPH,
            relationships=[{"target": "x", "type": "related_to"}],
        )
        with structlog.testing.capture_logs() as logs:
            await system.store(item)

        assert any(
            log["log_level"] == "warning" and "降级" in log["event"] for log in logs
        )
        assert await system._short_term.retrieve(item.id) == item

    async def test_forget(self):
        system = UnifiedMemorySystem(graph_store=InMemoryGraphStore())
        short = MemoryItem(content="待遗忘短期", memory_type=MemoryType.SHORT_TERM)
        graph = MemoryItem(content="待遗忘图谱", memory_type=MemoryType.GRAPH)
        await system.store(short)
        await system.store(graph)

        assert await system.forget(short.id) is True
        assert await system.forget(graph.id) is True
        assert await system.forget(short.id) is False
        assert await system._short_term.retrieve(short.id) is None
        assert system.graph is not None
        assert await system.graph.retrieve(graph.id) is None

    async def test_clear_all(self):
        system = UnifiedMemorySystem(graph_store=InMemoryGraphStore())
        await system.store(MemoryItem(content="清空短期", memory_type=MemoryType.SHORT_TERM))
        await system.store(MemoryItem(content="清空情景", memory_type=MemoryType.EPISODIC))
        await system.store(MemoryItem(content="清空图谱", memory_type=MemoryType.GRAPH))

        await system.clear_all()
        assert await system.retrieve("清空") == []
        context = await system.get_context("清空")
        assert all(items == [] for items in context.values())
