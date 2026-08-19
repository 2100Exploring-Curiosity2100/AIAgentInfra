"""运行时执行上下文

提供 RuntimeContext 模型，作为 AgentRuntime 向 Agent 注入会话、配额与可观测性
组件（CostTracker/TracingBackend）的载体。所有字段均为可选注入点。
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RuntimeQuota(BaseModel):
    """运行时资源配额"""

    max_cost: float | None = Field(default=None, description="最大成本预算（货币单位）")
    max_tasks: int | None = Field(default=None, description="最大任务执行数量")
    max_tokens: int | None = Field(default=None, description="最大token消耗量")


class RuntimeContext(BaseModel):
    """运行时执行上下文

    由 AgentRuntime 在启动 Agent 时注入。cost_tracker 与 tracing_backend
    的实际类型分别为 agent_infra_capability.observability 的 CostTracker 与
    TracingBackend，此处标注为 Any 以避免 agent 包对 capability 包的
    运行时依赖（防止潜在循环依赖）。
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    session_id: str | None = Field(default=None, description="会话标识")
    quota: RuntimeQuota | None = Field(default=None, description="资源配额")
    cost_tracker: Any | None = Field(
        default=None,
        description="成本追踪器（agent_infra_capability.observability.CostTracker）",
    )
    tracing_backend: Any | None = Field(
        default=None,
        description="追踪后端（agent_infra_capability.observability.TracingBackend）",
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")
