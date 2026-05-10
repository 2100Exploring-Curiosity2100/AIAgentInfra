from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class AgentType(str, Enum):
    """Agent 类型枚举"""
    RESEARCH = "research"
    CODE = "code"
    OPS = "ops"
    DATA = "data"
    GENERAL = "general"
    HERMES = "hermes"


class AgentStatus(str, Enum):
    """Agent 状态枚举"""
    IDLE = "idle"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"


class PBCTaskStatus(str, Enum):
    """PBC 任务状态枚举"""
    PLANNED = "planned"
    TESTING = "testing"
    BUILDING = "building"
    REVIEWING = "reviewing"
    FIXING = "fixing"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentConfig(BaseModel):
    """Agent 配置模型"""
    agent_id: str = Field(default_factory=lambda: str(uuid4()), description="Agent 唯一标识")
    agent_type: AgentType = Field(default=AgentType.GENERAL, description="Agent 类型")
    name: str = Field(default="Unnamed Agent", description="Agent 名称")
    description: str = Field(default="", description="Agent 描述")
    capabilities: List[str] = Field(default_factory=list, description="Agent 能力列表")
    max_retries: int = Field(default=3, description="最大重试次数")
    timeout: int = Field(default=300, description="超时时间（秒）")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class AgentContext(BaseModel):
    """Agent 上下文模型，提供 Agent 之间的上下文隔离"""
    context_id: str = Field(default_factory=lambda: str(uuid4()), description="上下文唯一标识")
    agent_id: str = Field(..., description="所属 Agent 的标识")
    session_id: str = Field(..., description="会话标识")
    messages: List[Dict[str, Any]] = Field(default_factory=list, description="消息列表")
    tools: List[str] = Field(default_factory=list, description="可用工具列表")
    memory_ref: Optional[str] = Field(default=None, description="记忆存储引用")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class AgentResult(BaseModel):
    """Agent 执行结果模型"""
    agent_id: str = Field(..., description="执行 Agent 的标识")
    task_id: str = Field(..., description="任务标识")
    status: AgentStatus = Field(default=AgentStatus.COMPLETED, description="执行状态")
    output: Any = Field(default=None, description="执行输出")
    error: Optional[str] = Field(default=None, description="错误信息")
    duration_ms: int = Field(default=0, description="执行耗时（毫秒）")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class TaskDefinition(BaseModel):
    """任务定义模型"""
    task_id: str = Field(default_factory=lambda: str(uuid4()), description="任务唯一标识")
    task_type: AgentType = Field(default=AgentType.GENERAL, description="任务类型")
    description: str = Field(..., description="任务描述")
    input_data: Any = Field(default=None, description="任务输入数据")
    dependencies: List[str] = Field(default_factory=list, description="依赖任务列表")
    priority: int = Field(default=0, description="优先级，数值越高优先级越高")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class TodoStatus(str, Enum):
    """待办事项状态枚举"""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class TodoItem(BaseModel):
    """待办事项模型，用于 DeepAgents 风格的任务分解"""
    id: str = Field(default_factory=lambda: str(uuid4()), description="待办事项唯一标识")
    content: str = Field(..., description="待办事项内容")
    status: TodoStatus = Field(default=TodoStatus.PENDING, description="待办事项状态")
    priority: int = Field(default=1, description="优先级")


class HermesAgentConfig(AgentConfig):
    """HermesAgent 专用配置

    v0.2.0 新增：
    - kanban_enabled: Kanban 多代理协作（v0.13.0）
    - goal_enabled: 目标锁定机制（/goal）
    - active_memory_enabled: 主动记忆机制
    """
    evolution_enabled: bool = Field(default=True, description="是否启用进化引擎")
    skill_nudge_enabled: bool = Field(default=True, description="是否启用技能提醒")
    session_search_enabled: bool = Field(default=True, description="是否启用会话搜索")
    auto_skill_creation: bool = Field(default=True, description="是否自动创建技能")
    min_success_for_skill: int = Field(default=3, description="自动创建技能所需的最小成功次数")
    kanban_enabled: bool = Field(default=True, description="是否启用 Kanban 多代理协作")
    goal_enabled: bool = Field(default=True, description="是否启用目标锁定机制")
    active_memory_enabled: bool = Field(default=True, description="是否启用主动记忆")


class SessionRecord(BaseModel):
    """会话搜索记录模型"""
    session_id: str = Field(..., description="会话唯一标识")
    agent_id: str = Field(..., description="Agent 标识")
    messages_summary: str = Field(default="", description="消息摘要")
    timestamp: str = Field(default="", description="时间戳")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class PBCTask(BaseModel):
    """PBC 子任务模型"""
    task_id: str = Field(default_factory=lambda: str(uuid4()), description="子任务唯一标识")
    description: str = Field(..., description="子任务描述")
    test_code: Optional[str] = Field(default=None, description="测试代码")
    impl_code: Optional[str] = Field(default=None, description="实现代码")
    review_result: Optional[str] = Field(default=None, description="审查结果")
    status: PBCTaskStatus = Field(default=PBCTaskStatus.PLANNED, description="子任务状态")


class PBCPlan(BaseModel):
    """PBC 计划模型"""
    plan_id: str = Field(default_factory=lambda: str(uuid4()), description="计划唯一标识")
    task_description: str = Field(..., description="任务描述")
    subtasks: List[PBCTask] = Field(default_factory=list, description="子任务列表")
    status: str = Field(default="planned", description="计划状态")
