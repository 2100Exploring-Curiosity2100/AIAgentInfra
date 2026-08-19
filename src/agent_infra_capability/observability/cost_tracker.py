"""成本追踪模块

提供模型定价（ModelPricing）、用量记录（CostUsageRecord）与成本追踪器（CostTracker），
支持按会话/模型聚合成本与预算超限回调。纯内存计算，无外部依赖。
"""

from collections.abc import Callable
from datetime import datetime, timezone

import structlog
from pydantic import BaseModel, ConfigDict, Field

logger = structlog.get_logger(__name__)


class ModelPricing(BaseModel):
    """模型定价信息"""

    model_config = ConfigDict(protected_namespaces=())

    model_name: str = Field(description="模型名称")
    input_price_per_1k: float = Field(description="每1000输入token价格")
    output_price_per_1k: float = Field(description="每1000输出token价格")
    currency: str = Field(default="USD", description="计价货币")


DEFAULT_PRICING: dict[str, ModelPricing] = {
    # 价格为估算值，仅供成本参考，实际价格以各厂商官方定价为准
    "gpt-4o": ModelPricing(
        model_name="gpt-4o", input_price_per_1k=0.0025, output_price_per_1k=0.01
    ),
    "gpt-4o-mini": ModelPricing(
        model_name="gpt-4o-mini", input_price_per_1k=0.00015, output_price_per_1k=0.0006
    ),
    "gpt-4.1": ModelPricing(
        model_name="gpt-4.1", input_price_per_1k=0.002, output_price_per_1k=0.008
    ),
    "claude-sonnet-4": ModelPricing(
        model_name="claude-sonnet-4", input_price_per_1k=0.003, output_price_per_1k=0.015
    ),
    "claude-opus-4": ModelPricing(
        model_name="claude-opus-4", input_price_per_1k=0.015, output_price_per_1k=0.075
    ),
    "glm-4-plus": ModelPricing(
        model_name="glm-4-plus", input_price_per_1k=0.007, output_price_per_1k=0.007
    ),
    "glm-4-flash": ModelPricing(
        model_name="glm-4-flash", input_price_per_1k=0.0, output_price_per_1k=0.0
    ),
    "deepseek-chat": ModelPricing(
        model_name="deepseek-chat", input_price_per_1k=0.00027, output_price_per_1k=0.0011
    ),
}
"""默认模型定价表（价格为估算值）"""


class CostUsageRecord(BaseModel):
    """单次调用的成本用量记录"""

    model_config = ConfigDict(protected_namespaces=())

    model: str = Field(description="模型名称")
    input_tokens: int = Field(description="输入token数")
    output_tokens: int = Field(description="输出token数")
    cost: float = Field(description="本次调用成本")
    session_id: str | None = Field(default=None, description="会话ID")
    agent_name: str | None = Field(default=None, description="Agent名称")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="记录时间"
    )


class CostTracker:
    """成本追踪器

    纯内存实现，记录每次模型调用的成本，支持按会话/模型聚合与预算超限回调。
    """

    def __init__(
        self,
        pricing: dict[str, ModelPricing] | None = None,
        budget_limit: float | None = None,
        on_budget_exceeded: Callable[[float, float], None] | None = None,
    ):
        self._pricing = pricing if pricing is not None else dict(DEFAULT_PRICING)
        self._budget_limit = budget_limit
        self._on_budget_exceeded = on_budget_exceeded
        self._records: list[CostUsageRecord] = []
        self._total_cost: float = 0.0
        self._budget_callback_fired = False

    def record(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        session_id: str | None = None,
        agent_name: str | None = None,
    ) -> float:
        """记录一次模型调用的用量，返回本次成本

        未知模型成本记为0并输出警告；累计成本首次超过预算时触发回调（仅一次）。
        """
        pricing = self._pricing.get(model)
        if pricing is None:
            logger.warning("未知模型，成本记为0", model=model)
            cost = 0.0
        else:
            cost = (
                input_tokens / 1000.0 * pricing.input_price_per_1k
                + output_tokens / 1000.0 * pricing.output_price_per_1k
            )
        self._records.append(
            CostUsageRecord(
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost=cost,
                session_id=session_id,
                agent_name=agent_name,
            )
        )
        self._total_cost += cost
        if (
            self._budget_limit is not None
            and not self._budget_callback_fired
            and self._total_cost > self._budget_limit
        ):
            self._budget_callback_fired = True
            logger.warning(
                "成本超出预算限制", total_cost=self._total_cost, budget_limit=self._budget_limit
            )
            if self._on_budget_exceeded is not None:
                self._on_budget_exceeded(self._total_cost, self._budget_limit)
        return cost

    def get_cost(self, session_id: str) -> float:
        """获取指定会话的累计成本"""
        return sum(r.cost for r in self._records if r.session_id == session_id)

    def get_total(self) -> float:
        """获取总成本"""
        return self._total_cost

    def get_breakdown(self) -> dict[str, float]:
        """按模型聚合成本"""
        breakdown: dict[str, float] = {}
        for r in self._records:
            breakdown[r.model] = breakdown.get(r.model, 0.0) + r.cost
        return breakdown

    def reset(self) -> None:
        """清空所有记录与累计成本"""
        self._records.clear()
        self._total_cost = 0.0
        self._budget_callback_fired = False
