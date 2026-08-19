"""LLMRouter 成本感知路由的复杂度容错测试

覆盖：metadata["complexity"] 为非数值/None/非有限值时回退默认复杂度不抛异常，
越界数值 clamp 到 [0, 1]，合法数值行为不变。
"""

import pytest

from agent_infra_infrastructure.llm import BaseLLMProvider, LLMRouter
from agent_infra_infrastructure.llm_ops import CostAwareSelector, ModelTier, TierModel
from agent_infra_infrastructure.models import LLMProviderConfig, LLMRouterConfig


def _tier_models() -> list[TierModel]:
    return [
        TierModel(model_name="gpt-premium", tier=ModelTier.PREMIUM, cost_per_1k_tokens=0.03),
        TierModel(model_name="gpt-standard", tier=ModelTier.STANDARD, cost_per_1k_tokens=0.01),
        TierModel(model_name="gpt-economy", tier=ModelTier.ECONOMY, cost_per_1k_tokens=0.001),
    ]


class _EchoProvider(BaseLLMProvider):
    async def generate(self, prompt: str, **kwargs) -> str:
        return f"来自 {self.provider_name} 的响应"

    async def embed(self, text: str) -> list[float]:
        return [0.1] * 1536


def _build_router() -> LLMRouter:
    config = LLMRouterConfig(
        default_provider="economy-p",
        providers=[
            LLMProviderConfig(provider_name="premium-p", model_name="gpt-premium"),
            LLMProviderConfig(provider_name="standard-p", model_name="gpt-standard"),
            LLMProviderConfig(provider_name="economy-p", model_name="gpt-economy"),
        ],
        routing_strategy="cost_aware",
    )
    router = LLMRouter(config, cost_selector=CostAwareSelector(_tier_models()))
    router._providers["premium-p"] = _EchoProvider("premium-p", "gpt-premium")
    router._providers["standard-p"] = _EchoProvider("standard-p", "gpt-standard")
    router._providers["economy-p"] = _EchoProvider("economy-p", "gpt-economy")
    return router


class TestComplexityResolution:
    """_resolve_complexity 的类型容错与区间约束"""

    @pytest.mark.parametrize(
        "raw",
        ["high", None, "", [0.9], {"a": 1}, object(), float("nan"), float("inf")],
    )
    def test_invalid_complexity_falls_back_to_default(self, raw):
        assert LLMRouter._resolve_complexity({"complexity": raw}) == 0.5

    def test_missing_metadata_uses_default(self):
        assert LLMRouter._resolve_complexity(None) == 0.5
        assert LLMRouter._resolve_complexity({}) == 0.5

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [(0.0, 0.0), (1.0, 1.0), (0.3, 0.3), ("0.8", 0.8), (1, 1.0), (-5, 0.0), (7.5, 1.0)],
    )
    def test_valid_and_out_of_range_values(self, raw, expected):
        assert LLMRouter._resolve_complexity({"complexity": raw}) == pytest.approx(expected)


class TestCostAwareRoutingTolerance:
    """非法 complexity 不得让 generate 整体失败"""

    async def test_non_numeric_complexity_uses_default_tier(self):
        router = _build_router()
        result = await router.generate("你好", metadata={"complexity": "high"})
        # 回退默认复杂度 0.5 → standard 档
        assert result == "来自 standard-p 的响应"

    async def test_none_complexity_uses_default_tier(self):
        router = _build_router()
        result = await router.generate("你好", metadata={"complexity": None})
        assert result == "来自 standard-p 的响应"

    async def test_out_of_range_complexity_clamped(self):
        router = _build_router()
        assert await router.generate("你好", metadata={"complexity": 99}) == (
            "来自 premium-p 的响应"
        )
        assert await router.generate("你好", metadata={"complexity": -3}) == (
            "来自 economy-p 的响应"
        )

    async def test_numeric_string_complexity_still_routes(self):
        router = _build_router()
        result = await router.generate("你好", metadata={"complexity": "0.9"})
        assert result == "来自 premium-p 的响应"
