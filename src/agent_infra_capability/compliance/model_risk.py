"""模型风险管理模块

提供模型风险等级枚举、模型风险档案（Pydantic）、风险登记表
（登记/查询/变更历史/用例审批），以及供外部指标系统
（CostTracker/Langfuse 等）联动的回调挂钩（本模块只提供挂钩不做集成）。
"""

from collections.abc import Callable
from datetime import datetime, timezone
from enum import Enum
from typing import Any

import structlog
from pydantic import BaseModel, ConfigDict, Field

logger = structlog.get_logger(__name__)

MetricEventCallback = Callable[[dict[str, Any]], None]


class ModelRiskLevel(str, Enum):
    """模型风险等级"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ModelRiskProfile(BaseModel):
    """模型风险档案"""

    model_config = ConfigDict(protected_namespaces=())

    model_name: str = Field(description="模型名称")
    version: str = Field(description="模型版本")
    risk_level: ModelRiskLevel = Field(description="风险等级")
    approved_use_cases: list[str] = Field(default_factory=list, description="已审批的使用场景")
    review_date: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="评审日期（UTC）"
    )
    notes: str = Field(default="", description="备注")


class ModelRiskRegistry:
    """模型风险登记表（含变更历史与指标联动挂钩）"""

    def __init__(self) -> None:
        self._profiles: dict[str, ModelRiskProfile] = {}
        self._history: dict[str, list[ModelRiskProfile]] = {}
        self._callbacks: list[MetricEventCallback] = []
        self._logger = logger.bind(component="ModelRiskRegistry")

    def register(self, profile: ModelRiskProfile) -> None:
        """登记（或更新）模型风险档案，同名模型自动保留历史版本"""
        self._history.setdefault(profile.model_name, []).append(profile)
        self._profiles[profile.model_name] = profile
        self._logger.info(
            "登记模型风险档案",
            model=profile.model_name,
            version=profile.version,
            risk_level=profile.risk_level.value,
        )

    def get(self, model_name: str) -> ModelRiskProfile | None:
        """查询模型当前（最新登记）风险档案"""
        return self._profiles.get(model_name)

    def list_profiles(self) -> list[ModelRiskProfile]:
        """列出全部模型的当前风险档案"""
        return list(self._profiles.values())

    def get_history(self, model_name: str) -> list[ModelRiskProfile]:
        """查询模型风险档案变更历史（按登记顺序）"""
        return list(self._history.get(model_name, []))

    def is_approved(self, model_name: str, use_case: str) -> bool:
        """判断模型是否已就指定用例获批（未登记模型一律不批）"""
        profile = self._profiles.get(model_name)
        if profile is None:
            return False
        return use_case in profile.approved_use_cases

    def on_metric_event(self, callback: MetricEventCallback) -> None:
        """注册指标事件回调（供 CostTracker/Langfuse 等集成方注入）"""
        self._callbacks.append(callback)

    def emit_metric_event(self, event: dict[str, Any]) -> None:
        """向所有已注册回调广播指标事件（回调异常不影响主流程）"""
        for callback in self._callbacks:
            try:
                callback(event)
            except Exception as e:
                self._logger.warning("指标事件回调执行失败", error=str(e))
