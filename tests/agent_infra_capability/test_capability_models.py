from datetime import datetime

from agent_infra_capability.models import (
    CapabilityConfig,
    MemoryItem,
    MemoryType,
    RAGChunk,
    RAGDocument,
    SkillDefinition,
    SkillSource,
    ToolDefinition,
    ToolParameter,
)


class TestToolParameter:
    def test_creation(self):
        param = ToolParameter(name="path", type="str", description="文件路径", required=True)
        assert param.name == "path"
        assert param.type == "str"
        assert param.description == "文件路径"
        assert param.required is True
        assert param.default is None

    def test_default_values(self):
        param = ToolParameter(name="count", type="int")
        assert param.description == ""
        assert param.required is True
        assert param.default is None

    def test_optional_parameter(self):
        param = ToolParameter(name="limit", type="int", required=False, default=10)
        assert param.required is False
        assert param.default == 10


class TestToolDefinition:
    def test_creation(self):
        params = [
            ToolParameter(name="path", type="str", description="文件路径", required=True),
        ]
        tool = ToolDefinition(name="file_read", description="读取文件", parameters=params)
        assert tool.name == "file_read"
        assert tool.description == "读取文件"
        assert len(tool.parameters) == 1
        assert tool.return_type == "str"

    def test_default_values(self):
        tool = ToolDefinition(name="test_tool")
        assert tool.description == ""
        assert tool.parameters == []
        assert tool.return_type == "str"


class TestMemoryItem:
    def test_creation(self):
        item = MemoryItem(content="测试内容", memory_type=MemoryType.SHORT_TERM)
        assert item.content == "测试内容"
        assert item.memory_type == MemoryType.SHORT_TERM
        assert item.id is not None
        assert isinstance(item.timestamp, datetime)
        assert item.metadata == {}

    def test_with_metadata(self):
        item = MemoryItem(
            content="测试",
            memory_type=MemoryType.EPISODIC,
            metadata={"session_id": "abc123"},
        )
        assert item.metadata["session_id"] == "abc123"
        assert item.memory_type == MemoryType.EPISODIC


class TestMemoryType:
    def test_values(self):
        assert MemoryType.SHORT_TERM == "short_term"
        assert MemoryType.EPISODIC == "episodic"
        assert MemoryType.SEMANTIC == "semantic"


class TestSkillDefinition:
    def test_creation(self):
        skill = SkillDefinition(name="web_search", description="网络搜索技能")
        assert skill.name == "web_search"
        assert skill.description == "网络搜索技能"
        assert skill.version == "1.0.0"
        assert skill.source == SkillSource.LOCAL
        assert skill.config_schema == {}
        assert skill.tags == []

    def test_with_tags(self):
        skill = SkillDefinition(
            name="code_gen",
            tags=["code", "generation"],
            source=SkillSource.CLAWHUB,
        )
        assert len(skill.tags) == 2
        assert skill.source == SkillSource.CLAWHUB


class TestSkillSource:
    def test_values(self):
        assert SkillSource.LOCAL == "local"
        assert SkillSource.CLAWHUB == "clawhub"
        assert SkillSource.AGENTSKILLS == "agentskills"


class TestRAGChunk:
    def test_creation(self):
        chunk = RAGChunk(document_id="doc-1", content="测试内容")
        assert chunk.document_id == "doc-1"
        assert chunk.content == "测试内容"
        assert chunk.id is not None
        assert chunk.embedding is None
        assert chunk.metadata == {}

    def test_with_embedding(self):
        chunk = RAGChunk(
            document_id="doc-1",
            content="测试",
            embedding=[0.1, 0.2, 0.3],
        )
        assert chunk.embedding == [0.1, 0.2, 0.3]


class TestRAGDocument:
    def test_creation(self):
        doc = RAGDocument(content="文档内容")
        assert doc.content == "文档内容"
        assert doc.id is not None
        assert doc.metadata == {}
        assert doc.chunks == []

    def test_with_chunks(self):
        doc = RAGDocument(
            content="文档内容",
            chunks=[
                RAGChunk(document_id="doc-1", content="块1"),
                RAGChunk(document_id="doc-1", content="块2"),
            ],
        )
        assert len(doc.chunks) == 2


class TestCapabilityConfig:
    def test_defaults(self):
        config = CapabilityConfig()
        assert config.tools_enabled is True
        assert config.memory_enabled is True
        assert config.skills_enabled is True
        assert config.rag_enabled is True
        assert config.observability_enabled is True

    def test_custom_values(self):
        config = CapabilityConfig(
            tools_enabled=False,
            memory_enabled=False,
        )
        assert config.tools_enabled is False
        assert config.memory_enabled is False
        assert config.skills_enabled is True
