"""成本感知模型选择器

按请求复杂度选择模型档位（PREMIUM/STANDARD/ECONOMY），
支持预算不足时自动降档与显式降级链查询。纯内存实现，无外部依赖。
"""

from collections.abc import Callable
from enum import Enum

import structlog
from pydantic import BaseModel, ConfigDict, Field

logger = structlog.get_logger(__name__)


class ModelTier(str, Enum):
    """模型档位"""

    PREMIUM = "premium"
    STANDARD = "standard"
    ECONOMY = "economy"


# 档位从高到低的顺序，用于降档
_TIER_ORDER: list[ModelTier] = [ModelTier.PREMIUM, ModelTier.STANDARD, ModelTier.ECONOMY]


class TierModel(BaseModel):
    """带档位标记的模型信息"""

    model_config = ConfigDict(protected_namespaces=())

    model_name: str = Field(description="模型名称")
    tier: ModelTier = Field(description="模型档位")
    cost_per_1k_tokens: float = Field(description="每1000 token成本")


class CostAwareSelector:
    """成本感知模型选择器

    根据请求复杂度（0-1）选择档位：>=0.7 选 PREMIUM、>=0.3 选 STANDARD、否则 ECONOMY；
    配置了预算查询函数且剩余预算低于阈值时自动降一档。
    """

    def __init__(
        self,
        models: list[TierModel],
        budget_remaining_fn: Callable[[], float] | None = None,
        budget_threshold: float = 1.0,
    ) -> None:
        if not models:
            raise ValueError("模型列表不能为空")
        self._models = list(models)
        self._budget_remaining_fn = budget_remaining_fn
        self._budget_threshold = budget_threshold

    def select(self, complexity: float) -> TierModel:
        """根据复杂度选择模型，预算不足时自动降一档"""
        tier = self._tier_for_complexity(complexity)
        if self._budget_remaining_fn is not None:
            remaining = self._budget_remaining_fn()
            if remaining < self._budget_threshold:
                downgraded = self._next_lower_tier(tier)
                if downgraded is not None:
                    logger.info(
                        "预算不足，模型档位自动降级",
                        remaining=remaining,
                        from_tier=tier.value,
                        to_tier=downgraded.value,
                    )
                    tier = downgraded
        model = self._cheapest_in_tier(tier)
        if model is None:
            # 目标档位无模型时逐级向下查找
            current: ModelTier | None = tier
            while current is not None and model is None:
                current = self._next_lower_tier(current)
                if current is not None:
                    model = self._cheapest_in_tier(current)
        if model is None:
            # 仍未命中则回退到全部模型中成本最低者
            model = min(self._models, key=lambda m: m.cost_per_1k_tokens)
        return model

    def downgrade_chain(self, model_name: str) -> TierModel | None:
        """按 premium→standard→economy 降级链返回下一档模型，无可降档时返回 None"""
        current = next((m for m in self._models if m.model_name == model_name), None)
        if current is None:
            return None
        tier: ModelTier | None = current.tier
        while tier is not None:
            tier = self._next_lower_tier(tier)
            if tier is None:
                return None
            candidate = self._cheapest_in_tier(tier)
            if candidate is not None:
                return candidate
        return None

    @staticmethod
    def _tier_for_complexity(complexity: float) -> ModelTier:
        """复杂度到档位的映射"""
        if complexity >= 0.7:
            return ModelTier.PREMIUM
        if complexity >= 0.3:
            return ModelTier.STANDARD
        return ModelTier.ECONOMY

    @staticmethod
    def _next_lower_tier(tier: ModelTier) -> ModelTier | None:
        """返回下一个更低档位，已是最低档时返回 None"""
        index = _TIER_ORDER.index(tier)
        if index + 1 < len(_TIER_ORDER):
            return _TIER_ORDER[index + 1]
        return None

    def _cheapest_in_tier(self, tier: ModelTier) -> TierModel | None:
        """返回指定档位内成本最低的模型"""
        candidates = [m for m in self._models if m.tier == tier]
        if not candidates:
            return None
        return min(candidates, key=lambda m: m.cost_per_1k_tokens)
