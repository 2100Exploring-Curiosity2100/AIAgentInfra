import pytest

from agent_infra_capability.config import CapabilitySettings
from agent_infra_capability.tools.registry import ToolRegistry
from agent_infra_capability.tools.builtin.file_ops import FileReadTool, FileWriteTool
from agent_infra_capability.tools.builtin.search import SearchTool
from agent_infra_capability.tools.mcp_adapter import register_mcp_tool
from agent_infra_capability.memory.short_term import ShortTermMemory
from agent_infra_capability.memory.manager import MemoryManager
from agent_infra_capability.models import MemoryItem, MemoryType
from agent_infra_capability.skills.registry import SkillRegistry
from agent_infra_capability.models import SkillDefinition, SkillSource
from agent_infra_capability.rag.processor import DocumentProcessor
from agent_infra_capability.rag.injector import ContextInjector
from agent_infra_capability.rag.pipeline import EmbeddingPipeline
from agent_infra_capability.models import RAGDocument, RAGChunk
from agent_infra_capability.observability.prometheus_exporter import PrometheusExporter
from agent_infra_capability.observability.grafana_config import GrafanaConfig
from agent_infra_capability.observability.elk_adapter import ELKAdapter


class TestCapabilitySettings:
    def test_defaults(self):
        settings = CapabilitySettings()
        assert settings.TOOLS_ENABLED is True
        assert settings.MEMORY_ENABLED is True
        assert settings.SKILLS_ENABLED is True
        assert settings.RAG_ENABLED is True
        assert settings.OBSERVABILITY_ENABLED is True
        assert settings.MEMORY_SHORT_TERM_MAX_ITEMS == 1000
        assert settings.MEMORY_EPISODIC_TTL == 3600
        assert settings.RAG_CHUNK_SIZE == 512
        assert settings.RAG_CHUNK_OVERLAP == 64

    def test_env_vars(self, monkeypatch):
        monkeypatch.setenv("CAP_TOOLS_ENABLED", "false")
        monkeypatch.setenv("CAP_MEMORY_SHORT_TERM_MAX_ITEMS", "500")
        settings = CapabilitySettings()
        assert settings.TOOLS_ENABLED is False
        assert settings.MEMORY_SHORT_TERM_MAX_ITEMS == 500


class TestToolRegistry:
    def test_register_and_get(self):
        registry = ToolRegistry()
        tool = SearchTool()
        registry.register(tool)
        assert "search" in registry.list()
        assert registry.get("search") is not None

    def test_get_nonexistent(self):
        registry = ToolRegistry()
        assert registry.get("nonexistent") is None

    def test_list(self):
        registry = ToolRegistry()
        registry.register(SearchTool())
        registry.register(FileReadTool())
        names = registry.list()
        assert "search" in names
        assert "file_read" in names

    @pytest.mark.asyncio
    async def test_execute(self):
        registry = ToolRegistry()
        registry.register(SearchTool())
        result = await registry.execute("search", query="测试", top_k=3)
        assert result["query"] == "测试"
        assert len(result["results"]) == 3

    @pytest.mark.asyncio
    async def test_execute_nonexistent(self):
        registry = ToolRegistry()
        with pytest.raises(ValueError, match="工具不存在"):
            await registry.execute("nonexistent")

    def test_unregister(self):
        registry = ToolRegistry()
        registry.register(SearchTool())
        registry.unregister("search")
        assert "search" not in registry.list()

    def test_mcp_adapter(self):
        tool = register_mcp_tool({
            "name": "mcp_test",
            "description": "MCP测试工具",
            "parameters": [
                {"name": "input", "type": "str", "description": "输入", "required": True},
            ],
        })
        assert tool.name == "mcp_test"
        assert tool.description == "MCP测试工具"


class TestShortTermMemory:
    @pytest.mark.asyncio
    async def test_store_and_retrieve(self):
        memory = ShortTermMemory(max_items=10)
        item = MemoryItem(content="测试内容", memory_type=MemoryType.SHORT_TERM)
        await memory.store("key1", item)
        result = await memory.retrieve("key1")
        assert result is not None
        assert result.content == "测试内容"

    @pytest.mark.asyncio
    async def test_retrieve_nonexistent(self):
        memory = ShortTermMemory()
        result = await memory.retrieve("nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_search(self):
        memory = ShortTermMemory()
        item1 = MemoryItem(content="Python编程语言", memory_type=MemoryType.SHORT_TERM)
        item2 = MemoryItem(content="Java编程语言", memory_type=MemoryType.SHORT_TERM)
        await memory.store("key1", item1)
        await memory.store("key2", item2)
        results = await memory.search("Python", top_k=5)
        assert len(results) >= 1
        assert any("Python" in r.content for r in results)

    @pytest.mark.asyncio
    async def test_eviction(self):
        memory = ShortTermMemory(max_items=2)
        item1 = MemoryItem(content="内容1", memory_type=MemoryType.SHORT_TERM)
        item2 = MemoryItem(content="内容2", memory_type=MemoryType.SHORT_TERM)
        item3 = MemoryItem(content="内容3", memory_type=MemoryType.SHORT_TERM)
        await memory.store("key1", item1)
        await memory.store("key2", item2)
        await memory.store("key3", item3)
        assert memory.size == 2
        assert await memory.retrieve("key1") is None

    @pytest.mark.asyncio
    async def test_clear(self):
        memory = ShortTermMemory()
        item = MemoryItem(content="测试", memory_type=MemoryType.SHORT_TERM)
        await memory.store("key1", item)
        await memory.clear()
        assert memory.size == 0


class TestMemoryManager:
    @pytest.mark.asyncio
    async def test_store_and_retrieve(self):
        manager = MemoryManager()
        item = MemoryItem(content="测试内容", memory_type=MemoryType.SHORT_TERM)
        await manager.store(item)
        results = await manager.retrieve("测试", top_k=5)
        assert len(results) >= 1

    @pytest.mark.asyncio
    async def test_routing(self):
        manager = MemoryManager()
        short_item = MemoryItem(content="短期记忆", memory_type=MemoryType.SHORT_TERM)
        await manager.store(short_item)
        result = await manager.short_term.retrieve(short_item.id)
        assert result is not None
        assert result.content == "短期记忆"

    @pytest.mark.asyncio
    async def test_get_context(self):
        manager = MemoryManager()
        item = MemoryItem(content="上下文测试", memory_type=MemoryType.SHORT_TERM)
        await manager.store(item)
        context = await manager.get_context("上下文")
        assert "short_term" in context
        assert "episodic" in context
        assert "semantic" in context


class TestSkillRegistry:
    def test_register_and_get(self):
        registry = SkillRegistry()
        skill = SkillDefinition(name="test_skill", description="测试技能")
        registry.register(skill)
        assert registry.get("test_skill") is not None
        assert registry.get("test_skill").name == "test_skill"

    def test_list(self):
        registry = SkillRegistry()
        registry.register(SkillDefinition(name="skill1"))
        registry.register(SkillDefinition(name="skill2"))
        skills = registry.list()
        assert len(skills) == 2

    def test_search(self):
        registry = SkillRegistry()
        registry.register(SkillDefinition(name="web_search", description="网络搜索", tags=["search"]))
        results = registry.search("search")
        assert len(results) >= 1

    def test_uninstall(self):
        registry = SkillRegistry()
        registry.register(SkillDefinition(name="test_skill"))
        assert registry.uninstall("test_skill") is True
        assert registry.get("test_skill") is None


class TestDocumentProcessor:
    def test_chunk_document_small(self):
        processor = DocumentProcessor()
        doc = RAGDocument(content="短文档内容")
        chunks = processor.chunk_document(doc, chunk_size=512, overlap=64)
        assert len(chunks) == 1
        assert chunks[0].document_id == doc.id

    def test_chunk_document_large(self):
        processor = DocumentProcessor()
        doc = RAGDocument(content="这是一段很长的文档内容。" * 100)
        chunks = processor.chunk_document(doc, chunk_size=100, overlap=20)
        assert len(chunks) > 1

    def test_clean_text(self):
        processor = DocumentProcessor()
        text = "  多余   空格  \n\n  "
        cleaned = processor.clean_text(text)
        assert "  " not in cleaned
        assert cleaned.strip() == cleaned

    def test_extract_metadata(self):
        processor = DocumentProcessor()
        doc = RAGDocument(content="测试文档", metadata={"source": "test"})
        metadata = processor.extract_metadata(doc)
        assert metadata["document_id"] == doc.id
        assert metadata["source"] == "test"
        assert "content_length" in metadata


class TestContextInjector:
    def test_inject_context(self):
        injector = ContextInjector()
        chunks = [
            RAGChunk(document_id="doc-1", content="上下文内容1", metadata={"source": "文件A"}),
            RAGChunk(document_id="doc-1", content="上下文内容2", metadata={"source": "文件B"}),
        ]
        result = injector.inject_context("测试问题", chunks)
        assert "参考上下文" in result
        assert "测试问题" in result
        assert "上下文内容1" in result

    def test_inject_context_empty(self):
        injector = ContextInjector()
        result = injector.inject_context("测试问题", [])
        assert result == "测试问题"

    def test_format_chunks(self):
        injector = ContextInjector()
        chunks = [
            RAGChunk(document_id="doc-1", content="内容1"),
            RAGChunk(document_id="doc-1", content="内容2"),
        ]
        result = injector.format_chunks(chunks)
        assert "内容1" in result
        assert "内容2" in result


class TestPrometheusExporter:
    def test_increment_counter(self):
        exporter = PrometheusExporter()
        exporter.increment_counter("agent_execution_counter")
        assert exporter.counters["agent_execution_counter"] == 1

    def test_get_metrics(self):
        exporter = PrometheusExporter()
        exporter.increment_counter("tool_call_counter", 5)
        metrics = exporter.get_metrics()
        assert "tool_call_counter 5" in metrics


class TestGrafanaConfig:
    def test_generate_dashboard(self):
        config = GrafanaConfig()
        dashboard = config.generate_dashboard()
        assert "dashboard" in dashboard
        assert "panels" in dashboard["dashboard"]
        assert len(dashboard["dashboard"]["panels"]) > 0

    def test_to_json(self):
        config = GrafanaConfig()
        json_str = config.to_json()
        assert "AI Agent Infra" in json_str


class TestELKAdapter:
    def test_format_log_entry(self):
        adapter = ELKAdapter()
        entry = adapter.format_log_entry("INFO", "测试消息", {"key": "value"})
        assert entry["level"] == "INFO"
        assert entry["message"] == "测试消息"
        assert entry["context"]["key"] == "value"
        assert "@timestamp" in entry

    def test_format_to_json(self):
        adapter = ELKAdapter()
        json_str = adapter.format_to_json("ERROR", "错误消息")
        assert "ERROR" in json_str
        assert "错误消息" in json_str
