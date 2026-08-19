"""Langfuse 追踪后端与成本追踪测试

覆盖 create_tracing_backend 工厂、LangfuseBackend 降级路径、
LangSmithBackend 弃用警告与 CostTracker 成本计算逻辑。
"""

import pytest

from agent_infra_capability.observability import (
    CostTracker,
    LangfuseBackend,
    LangSmithBackend,
    ModelPricing,
    TracingBackend,
    create_tracing_backend,
)
from agent_infra_capability.observability.cost_tracker import DEFAULT_PRICING


class TestCreateTracingBackend:
    """create_tracing_backend 工厂函数测试"""

    def test_create_langfuse_backend(self) -> None:
        backend = create_tracing_backend("langfuse")
        assert isinstance(backend, LangfuseBackend)
        assert isinstance(backend, TracingBackend)

    def test_create_langsmith_backend_warns(self) -> None:
        with pytest.warns(DeprecationWarning, match="LangSmithBackend 已弃用"):
            backend = create_tracing_backend("langsmith")
        assert isinstance(backend, LangSmithBackend)

    def test_create_unknown_backend_raises(self) -> None:
        with pytest.raises(ValueError, match="未知的追踪后端类型"):
            create_tracing_backend("unknown")

    def test_default_backend_is_langfuse(self) -> None:
        backend = create_tracing_backend()
        assert isinstance(backend, LangfuseBackend)

    def test_kwargs_passed_to_backend(self) -> None:
        backend = create_tracing_backend("langfuse", host="https://self-hosted.example.com")
        assert isinstance(backend, LangfuseBackend)
        assert backend._host == "https://self-hosted.example.com"


class TestLangfuseBackendFallback:
    """LangfuseBackend 无密钥/无依赖时的内存降级路径测试"""

    async def test_start_trace_returns_id(self) -> None:
        backend = LangfuseBackend()
        trace_id = await backend.start_trace("测试追踪", metadata={"key": "value"})
        assert trace_id in backend._traces
        assert backend._traces[trace_id]["name"] == "测试追踪"
        assert backend._traces[trace_id]["metadata"] == {"key": "value"}
        assert backend._traces[trace_id]["status"] == "running"

    async def test_end_trace_marks_completed(self) -> None:
        backend = LangfuseBackend()
        trace_id = await backend.start_trace("测试追踪")
        await backend.end_trace(trace_id, result={"answer": 42})
        assert backend._traces[trace_id]["status"] == "completed"
        assert backend._traces[trace_id]["result"] == {"answer": 42}

    async def test_log_event_appends(self) -> None:
        backend = LangfuseBackend()
        trace_id = await backend.start_trace("测试追踪")
        await backend.log_event(trace_id, "步骤1", data={"detail": "ok"})
        await backend.log_event(trace_id, "步骤2")
        events = backend._traces[trace_id]["events"]
        assert len(events) == 2
        assert events[0] == {"event": "步骤1", "data": {"detail": "ok"}}
        assert events[1] == {"event": "步骤2", "data": {}}

    async def test_unknown_trace_id_is_noop(self) -> None:
        backend = LangfuseBackend()
        await backend.end_trace("不存在的ID")
        await backend.log_event("不存在的ID", "事件")
        assert "不存在的ID" not in backend._traces

    def test_disabled_without_keys(self) -> None:
        backend = LangfuseBackend()
        assert backend._enabled is False
        assert backend._client is None


class TestLangSmithBackendDeprecation:
    """LangSmithBackend 弃用警告测试"""

    def test_init_emits_deprecation_warning(self) -> None:
        with pytest.warns(DeprecationWarning, match="请迁移至 LangfuseBackend"):
            LangSmithBackend()

    async def test_still_functional_after_warning(self) -> None:
        with pytest.warns(DeprecationWarning):
            backend = LangSmithBackend()
        trace_id = await backend.start_trace("旧后端追踪")
        await backend.log_event(trace_id, "事件")
        await backend.end_trace(trace_id)
        assert backend._traces[trace_id]["status"] == "completed"


class TestCostTracker:
    """CostTracker 成本追踪测试"""

    def test_known_model_cost(self) -> None:
        tracker = CostTracker()
        cost = tracker.record("gpt-4o", input_tokens=1000, output_tokens=1000)
        pricing = DEFAULT_PRICING["gpt-4o"]
        expected = pricing.input_price_per_1k + pricing.output_price_per_1k
        assert cost == pytest.approx(expected)
        assert tracker.get_total() == pytest.approx(expected)

    def test_unknown_model_cost_is_zero(self) -> None:
        tracker = CostTracker()
        cost = tracker.record("未知模型", input_tokens=1000, output_tokens=1000)
        assert cost == 0.0
        assert tracker.get_total() == 0.0

    def test_custom_pricing(self) -> None:
        pricing = {
            "my-model": ModelPricing(
                model_name="my-model", input_price_per_1k=1.0, output_price_per_1k=2.0
            )
        }
        tracker = CostTracker(pricing=pricing)
        cost = tracker.record("my-model", input_tokens=500, output_tokens=500)
        assert cost == pytest.approx(0.5 * 1.0 + 0.5 * 2.0)

    def test_session_aggregation(self) -> None:
        tracker = CostTracker()
        tracker.record("gpt-4o", 1000, 0, session_id="s1")
        tracker.record("gpt-4o", 1000, 0, session_id="s1")
        tracker.record("gpt-4o", 1000, 0, session_id="s2")
        pricing = DEFAULT_PRICING["gpt-4o"]
        assert tracker.get_cost("s1") == pytest.approx(2 * pricing.input_price_per_1k)
        assert tracker.get_cost("s2") == pytest.approx(pricing.input_price_per_1k)
        assert tracker.get_cost("不存在的会话") == 0.0

    def test_breakdown_by_model(self) -> None:
        tracker = CostTracker()
        tracker.record("gpt-4o", 1000, 0)
        tracker.record("gpt-4o", 1000, 0)
        tracker.record("deepseek-chat", 1000, 0)
        breakdown = tracker.get_breakdown()
        assert set(breakdown) == {"gpt-4o", "deepseek-chat"}
        assert breakdown["gpt-4o"] == pytest.approx(
            2 * DEFAULT_PRICING["gpt-4o"].input_price_per_1k
        )
        assert breakdown["deepseek-chat"] == pytest.approx(
            DEFAULT_PRICING["deepseek-chat"].input_price_per_1k
        )

    def test_budget_callback_fired_once(self) -> None:
        calls: list[tuple[float, float]] = []

        def on_exceeded(total: float, limit: float) -> None:
            calls.append((total, limit))

        tracker = CostTracker(budget_limit=0.01, on_budget_exceeded=on_exceeded)
        tracker.record("gpt-4o", 10000, 0)  # 0.025 > 0.01，触发回调
        tracker.record("gpt-4o", 10000, 0)  # 已触发过，不再重复
        assert len(calls) == 1
        assert calls[0][1] == 0.01
        assert calls[0][0] > 0.01

    def test_reset(self) -> None:
        tracker = CostTracker(budget_limit=0.01)
        tracker.record("gpt-4o", 10000, 0, session_id="s1")
        tracker.reset()
        assert tracker.get_total() == 0.0
        assert tracker.get_cost("s1") == 0.0
        assert tracker.get_breakdown() == {}
        assert tracker._budget_callback_fired is False
