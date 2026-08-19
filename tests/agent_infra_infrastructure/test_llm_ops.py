"""LLMOps 模块测试：成本感知选择器、提示词注册表、实验追踪器与 cost_aware 路由"""

import pytest

from agent_infra_infrastructure.llm import BaseLLMProvider, LLMRouter
from agent_infra_infrastructure.llm_ops import (
    CostAwareSelector,
    ExperimentTracker,
    ExperimentVariant,
    ModelTier,
    PromptRegistry,
    TierModel,
)
from agent_infra_infrastructure.models import (
    InfrastructureConfig,
    LLMOpsConfig,
    LLMProviderConfig,
    LLMRouterConfig,
)


def _tier_models() -> list[TierModel]:
    return [
        TierModel(model_name="gpt-premium", tier=ModelTier.PREMIUM, cost_per_1k_tokens=0.03),
        TierModel(model_name="gpt-standard", tier=ModelTier.STANDARD, cost_per_1k_tokens=0.01),
        TierModel(model_name="gpt-economy", tier=ModelTier.ECONOMY, cost_per_1k_tokens=0.001),
    ]


class TestCostAwareSelector:
    def test_select_three_tiers(self):
        selector = CostAwareSelector(_tier_models())
        assert selector.select(0.9).tier == ModelTier.PREMIUM
        assert selector.select(0.7).tier == ModelTier.PREMIUM
        assert selector.select(0.5).tier == ModelTier.STANDARD
        assert selector.select(0.3).tier == ModelTier.STANDARD
        assert selector.select(0.1).tier == ModelTier.ECONOMY

    def test_budget_downgrade(self):
        selector = CostAwareSelector(_tier_models(), budget_remaining_fn=lambda: 0.0)
        # 预算不足时自动降一档
        assert selector.select(0.9).tier == ModelTier.STANDARD
        assert selector.select(0.5).tier == ModelTier.ECONOMY
        # 最低档无法再降
        assert selector.select(0.1).tier == ModelTier.ECONOMY

    def test_budget_sufficient_no_downgrade(self):
        selector = CostAwareSelector(_tier_models(), budget_remaining_fn=lambda: 100.0)
        assert selector.select(0.9).tier == ModelTier.PREMIUM

    def test_select_falls_through_empty_tier(self):
        models = [
            TierModel(model_name="only-eco", tier=ModelTier.ECONOMY, cost_per_1k_tokens=0.001),
        ]
        selector = CostAwareSelector(models)
        assert selector.select(0.9).model_name == "only-eco"

    def test_downgrade_chain(self):
        selector = CostAwareSelector(_tier_models())
        assert selector.downgrade_chain("gpt-premium").model_name == "gpt-standard"
        assert selector.downgrade_chain("gpt-standard").model_name == "gpt-economy"
        assert selector.downgrade_chain("gpt-economy") is None
        assert selector.downgrade_chain("unknown-model") is None

    def test_empty_models_raises(self):
        with pytest.raises(ValueError):
            CostAwareSelector([])


class TestPromptRegistry:
    def test_register_version_increment(self):
        registry = PromptRegistry()
        v1 = registry.register("greet", "你好 {name}", ["name"])
        v2 = registry.register("greet", "您好 {name}！", ["name"])
        assert v1.version == 1
        assert v2.version == 2
        assert not v1.active

    def test_activate_only_one_active(self):
        registry = PromptRegistry()
        registry.register("greet", "v1 {name}", ["name"])
        registry.register("greet", "v2 {name}", ["name"])
        registry.activate("greet", 1)
        assert registry.get_active("greet").version == 1
        registry.activate("greet", 2)
        active = registry.get_active("greet")
        assert active.version == 2
        # 同名仅一个激活
        assert sum(1 for v in registry.history("greet") if v.active) == 1

    def test_activate_invalid_raises(self):
        registry = PromptRegistry()
        with pytest.raises(ValueError):
            registry.activate("missing", 1)
        registry.register("greet", "v1", [])
        with pytest.raises(ValueError):
            registry.activate("greet", 99)

    def test_render_and_variable_validation(self):
        registry = PromptRegistry()
        registry.register("greet", "你好 {name}，今天是{day}", ["name", "day"])
        registry.activate("greet", 1)
        assert registry.render("greet", name="张三", day="周五") == "你好 张三，今天是周五"
        with pytest.raises(ValueError):
            registry.render("greet", name="张三")

    def test_render_without_active_raises(self):
        registry = PromptRegistry()
        registry.register("greet", "你好", [])
        with pytest.raises(ValueError):
            registry.render("greet")

    def test_history(self):
        registry = PromptRegistry()
        registry.register("greet", "v1", [])
        registry.register("greet", "v2", [])
        history = registry.history("greet")
        assert [v.version for v in history] == [1, 2]
        assert registry.history("missing") == []


class TestExperimentTracker:
    def test_weight_validation(self):
        tracker = ExperimentTracker()
        with pytest.raises(ValueError):
            tracker.create_experiment(
                "exp1",
                [
                    ExperimentVariant(name="a", weight=0.5),
                    ExperimentVariant(name="b", weight=0.3),
                ],
            )
        # 权重和为 1 时创建成功
        tracker.create_experiment(
            "exp1",
            [
                ExperimentVariant(name="a", weight=0.5),
                ExperimentVariant(name="b", weight=0.5),
            ],
        )

    def test_assign_stable_bucketing(self):
        tracker = ExperimentTracker()
        tracker.create_experiment(
            "exp1",
            [
                ExperimentVariant(name="a", weight=0.5),
                ExperimentVariant(name="b", weight=0.5),
            ],
        )
        # 同一用户多次分配结果稳定
        for user_id in ["u1", "u2", "u3", "u100"]:
            first = tracker.assign("exp1", user_id)
            assert all(tracker.assign("exp1", user_id) == first for _ in range(5))
        # 大样本下两个变体都会被命中
        assigned = {tracker.assign("exp1", f"user-{i}") for i in range(200)}
        assert assigned == {"a", "b"}

    def test_assign_unknown_experiment_raises(self):
        tracker = ExperimentTracker()
        with pytest.raises(ValueError):
            tracker.assign("missing", "u1")

    def test_metric_mean(self):
        tracker = ExperimentTracker()
        tracker.create_experiment(
            "exp1",
            [
                ExperimentVariant(name="a", weight=0.5),
                ExperimentVariant(name="b", weight=0.5),
            ],
        )
        tracker.record_metric("exp1", "a", "latency", 1.0)
        tracker.record_metric("exp1", "a", "latency", 3.0)
        tracker.record_metric("exp1", "b", "latency", 2.0)
        results = tracker.get_results("exp1")
        assert results["a"]["latency"] == pytest.approx(2.0)
        assert results["b"]["latency"] == pytest.approx(2.0)
        assert tracker.get_results("missing") == {}


class _EchoProvider(BaseLLMProvider):
    async def generate(self, prompt: str, **kwargs) -> str:
        return f"来自 {self.provider_name} 的响应"

    async def embed(self, text: str) -> list[float]:
        return [0.1] * 1536


class TestCostAwareRouting:
    def _build_router(self) -> LLMRouter:
        config = LLMRouterConfig(
            default_provider="economy-p",
            providers=[
                LLMProviderConfig(provider_name="premium-p", model_name="gpt-premium"),
                LLMProviderConfig(provider_name="economy-p", model_name="gpt-economy"),
            ],
            routing_strategy="cost_aware",
        )
        router = LLMRouter(config, cost_selector=CostAwareSelector(_tier_models()))
        router._providers["premium-p"] = _EchoProvider("premium-p", "gpt-premium")
        router._providers["economy-p"] = _EchoProvider("economy-p", "gpt-economy")
        return router

    async def test_high_complexity_routes_premium(self):
        router = self._build_router()
        result = await router.generate("你好", metadata={"complexity": 0.9})
        assert result == "来自 premium-p 的响应"

    async def test_low_complexity_routes_economy(self):
        router = self._build_router()
        result = await router.generate("你好", metadata={"complexity": 0.1})
        assert result == "来自 economy-p 的响应"

    async def test_unmatched_model_falls_back_to_default(self):
        # 默认复杂度 0.5 → gpt-standard，未配置对应 provider，回退默认提供者
        router = self._build_router()
        result = await router.generate("你好")
        assert result == "来自 economy-p 的响应"

    async def test_cost_aware_without_selector_falls_back(self):
        config = LLMRouterConfig(
            default_provider="economy-p",
            providers=[
                LLMProviderConfig(provider_name="economy-p", model_name="gpt-economy"),
            ],
            routing_strategy="cost_aware",
        )
        router = LLMRouter(config)
        router._providers["economy-p"] = _EchoProvider("economy-p", "gpt-economy")
        result = await router.generate("你好")
        assert result == "来自 economy-p 的响应"


def test_llm_ops_config_defaults():
    config = LLMOpsConfig()
    assert config.enable_cost_tracking is False
    assert config.budget_limit is None
    assert config.default_tier == "standard"
    assert config.metadata == {}


def test_infrastructure_config_has_llm_ops():
    config = InfrastructureConfig(llm=LLMRouterConfig(default_provider="openai"))
    assert isinstance(config.llm_ops, LLMOpsConfig)


def test_router_config_accepts_cost_aware():
    config = LLMRouterConfig(default_provider="openai", routing_strategy="cost_aware")
    assert config.routing_strategy == "cost_aware"
