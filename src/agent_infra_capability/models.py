from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class ToolParameter(BaseModel):
    """工具参数定义"""
    name: str = Field(..., description="参数名称")
    type: str = Field(..., description="参数类型")
    description: str = Field(default="", description="参数描述")
    required: bool = Field(default=True, description="是否必填")
    default: Any | None = Field(default=None, description="默认值")


class ToolDefinition(BaseModel):
    """工具定义"""
    name: str = Field(..., description="工具名称")
    description: str = Field(default="", description="工具描述")
    parameters: list[ToolParameter] = Field(default_factory=list, description="参数列表")
    return_type: str = Field(default="str", description="返回值类型")


class MemoryType(str, Enum):
    """记忆类型枚举"""
    SHORT_TERM = "short_term"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    GRAPH = "graph"


class MemoryItem(BaseModel):
    """记忆条目"""
    id: str = Field(default_factory=lambda: str(uuid4()), description="记忆ID")
    content: str = Field(..., description="记忆内容")
    metadata: dict[str, Any] = Field(default_factory=dict, description="元数据")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="时间戳"
    )
    memory_type: MemoryType = Field(..., description="记忆类型")
    relationships: list[dict[str, Any]] = Field(default_factory=list, description="关联关系列表")
    importance: float = Field(default=0.5, description="重要性评分(0-1)")


class SkillSource(str, Enum):
    """技能来源枚举"""
    LOCAL = "local"
    CLAWHUB = "clawhub"
    AGENTSKILLS = "agentskills"


class SkillDefinition(BaseModel):
    """技能定义"""
    name: str = Field(..., description="技能名称")
    version: str = Field(default="1.0.0", description="技能版本")
    description: str = Field(default="", description="技能描述")
    source: SkillSource = Field(default=SkillSource.LOCAL, description="技能来源")
    config_schema: dict[str, Any] = Field(default_factory=dict, description="配置模式")
    tags: list[str] = Field(default_factory=list, description="标签列表")


class RAGChunk(BaseModel):
    """RAG文档块"""
    id: str = Field(default_factory=lambda: str(uuid4()), description="块ID")
    document_id: str = Field(..., description="所属文档ID")
    content: str = Field(..., description="块内容")
    embedding: list[float] | None = Field(default=None, description="嵌入向量")
    metadata: dict[str, Any] = Field(default_factory=dict, description="元数据")


class RAGDocument(BaseModel):
    """RAG文档"""
    id: str = Field(default_factory=lambda: str(uuid4()), description="文档ID")
    content: str = Field(..., description="文档内容")
    metadata: dict[str, Any] = Field(default_factory=dict, description="元数据")
    chunks: list[RAGChunk] = Field(default_factory=list, description="文档块列表")


class CapabilityConfig(BaseModel):
    """能力层配置"""
    tools_enabled: bool = Field(default=True, description="是否启用工具系统")
    memory_enabled: bool = Field(default=True, description="是否启用记忆系统")
    skills_enabled: bool = Field(default=True, description="是否启用技能系统")
    rag_enabled: bool = Field(default=True, description="是否启用RAG系统")
    observability_enabled: bool = Field(default=True, description="是否启用可观测性系统")
