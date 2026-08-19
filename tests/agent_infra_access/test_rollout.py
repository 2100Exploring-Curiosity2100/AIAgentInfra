"""Rollout 灰度发布模块测试用例"""
import hashlib

import pytest

from agent_infra_access.rollout import (
    CANARY_VARIANT,
    STABLE_VARIANT,
    CanaryConfig,
    CanaryController,
    CanaryStatus,
    FeatureFlag,
    FeatureFlagStore,
)


def _bucket(flag_name: str, user_id: str) -> int:
    """与实现一致的分桶算法，用于验证确定性"""
    return int(hashlib.md5(f"{flag_name}:{user_id}".encode()).hexdigest(), 16) % 100


class TestFeatureFlagStore:
    """测试特性开关存储"""

    def test_set_get_delete_list(self):
        """测试开关的增删查列"""
        store = FeatureFlagStore()
        flag = FeatureFlag(name="new_ui", enabled=True, rollout_percentage=50.0)
        store.set_flag(flag)

        assert store.get_flag("new_ui") == flag
        assert store.list_flags() == [flag]

        store.delete_flag("new_ui")
        assert store.get_flag("new_ui") is None
        assert store.list_flags() == []

    def test_missing_flag_disabled(self):
        """测试不存在的开关返回 False"""
        store = FeatureFlagStore()
        assert not store.is_enabled("no_such_flag", "user_001")

    def test_disabled_flag(self):
        """测试 enabled=False 时始终返回 False"""
        store = FeatureFlagStore()
        store.set_flag(
            FeatureFlag(
                name="dark_mode",
                enabled=False,
                rollout_percentage=100.0,
                user_allowlist=["user_001"],
            )
        )
        assert not store.is_enabled("dark_mode", "user_001")

    def test_allowlist_hit(self):
        """测试白名单用户直接命中"""
        store = FeatureFlagStore()
        store.set_flag(
            FeatureFlag(
                name="beta",
                enabled=True,
                rollout_percentage=0.0,
                user_allowlist=["vip_user"],
            )
        )
        assert store.is_enabled("beta", "vip_user")
        assert not store.is_enabled("beta", "normal_user")

    def test_percentage_bucket_deterministic(self):
        """测试百分比分桶结果确定性（同一用户多次判定结果一致）"""
        store = FeatureFlagStore()
        store.set_flag(FeatureFlag(name="exp", enabled=True, rollout_percentage=50.0))

        for user_id in [f"user_{i}" for i in range(20)]:
            expected = _bucket("exp", user_id) < 50.0
            results = {store.is_enabled("exp", user_id) for _ in range(5)}
            assert results == {expected}

    def test_percentage_zero_boundary(self):
        """测试百分比为 0 时所有用户均不命中"""
        store = FeatureFlagStore()
        store.set_flag(FeatureFlag(name="zero", enabled=True, rollout_percentage=0.0))
        for user_id in [f"user_{i}" for i in range(50)]:
            assert not store.is_enabled("zero", user_id)

    def test_percentage_full_boundary(self):
        """测试百分比为 100 时所有用户均命中"""
        store = FeatureFlagStore()
        store.set_flag(FeatureFlag(name="full", enabled=True, rollout_percentage=100.0))
        for user_id in [f"user_{i}" for i in range(50)]:
            assert store.is_enabled("full", user_id)

    def test_none_user_id(self):
        """测试 user_id 为 None 时仅百分比 >=100 才生效"""
        store = FeatureFlagStore()
        store.set_flag(FeatureFlag(name="half", enabled=True, rollout_percentage=99.0))
        store.set_flag(FeatureFlag(name="full", enabled=True, rollout_percentage=100.0))

        assert not store.is_enabled("half", None)
        assert not store.is_enabled("half")
        assert store.is_enabled("full", None)


class TestCanaryStateMachine:
    """测试金丝雀发布状态机"""

    def test_initial_status_pending(self):
        """测试初始状态为 PENDING"""
        controller = CanaryController(CanaryConfig(name="release_v2"))
        assert controller.status == CanaryStatus.PENDING

    def test_start_transition(self):
        """测试 PENDING -> RUNNING"""
        controller = CanaryController(CanaryConfig(name="release_v2"))
        controller.start()
        assert controller.status == CanaryStatus.RUNNING

    def test_promote_transition(self):
        """测试 RUNNING -> PROMOTED"""
        controller = CanaryController(CanaryConfig(name="release_v2"))
        controller.start()
        controller.promote()
        assert controller.status == CanaryStatus.PROMOTED

    def test_rollback_transition(self):
        """测试 RUNNING -> ROLLED_BACK"""
        controller = CanaryController(CanaryConfig(name="release_v2"))
        controller.start()
        controller.rollback()
        assert controller.status == CanaryStatus.ROLLED_BACK

    def test_illegal_transitions(self):
        """测试非法状态转换抛出 ValueError"""
        controller = CanaryController(CanaryConfig(name="release_v2"))
        with pytest.raises(ValueError):
            controller.promote()
        with pytest.raises(ValueError):
            controller.rollback()

        controller.start()
        with pytest.raises(ValueError):
            controller.start()

        controller.promote()
        with pytest.raises(ValueError):
            controller.rollback()
        with pytest.raises(ValueError):
            controller.start()


class TestCanaryRouting:
    """测试金丝雀分流"""

    def test_route_only_when_running(self):
        """测试仅 RUNNING 状态才分流到 canary"""
        controller = CanaryController(
            CanaryConfig(name="release_v2", canary_percentage=100.0)
        )
        assert controller.route("user_001") == STABLE_VARIANT

        controller.start()
        assert controller.route("user_001") == CANARY_VARIANT

        controller.rollback()
        assert controller.route("user_001") == STABLE_VARIANT

    def test_route_bucket_stability(self):
        """测试分桶稳定性：同一用户多次分流结果一致"""
        controller = CanaryController(
            CanaryConfig(name="release_v2", canary_percentage=30.0)
        )
        controller.start()

        for user_id in [f"user_{i}" for i in range(20)]:
            results = {controller.route(user_id) for _ in range(5)}
            assert len(results) == 1
            expected = (
                CANARY_VARIANT if _bucket("release_v2", user_id) < 30.0 else STABLE_VARIANT
            )
            assert results == {expected}

    def test_route_none_user(self):
        """测试 user_id 为 None 时仅百分比 >=100 才走 canary"""
        partial = CanaryController(CanaryConfig(name="partial", canary_percentage=50.0))
        partial.start()
        assert partial.route(None) == STABLE_VARIANT

        full = CanaryController(CanaryConfig(name="full", canary_percentage=100.0))
        full.start()
        assert full.route(None) == CANARY_VARIANT

    def test_route_after_promote_all_canary(self):
        """测试 PROMOTED（全量发布）后任意用户均路由到 canary"""
        controller = CanaryController(
            CanaryConfig(name="release_v2", canary_percentage=10.0)
        )
        controller.start()
        controller.promote()

        for user_id in [f"user_{i}" for i in range(50)]:
            assert controller.route(user_id) == CANARY_VARIANT
        assert controller.route(None) == CANARY_VARIANT

    def test_route_after_rollback_all_stable(self):
        """测试 ROLLED_BACK 后任意用户均路由到 stable"""
        controller = CanaryController(
            CanaryConfig(name="release_v2", canary_percentage=100.0)
        )
        controller.start()
        controller.rollback()

        for user_id in [f"user_{i}" for i in range(50)]:
            assert controller.route(user_id) == STABLE_VARIANT
        assert controller.route(None) == STABLE_VARIANT


class TestCanaryEvaluation:
    """测试金丝雀自动评估"""

    def test_healthy_keeps_running(self):
        """测试健康指标下保持 RUNNING"""
        controller = CanaryController(
            CanaryConfig(name="release_v2", min_samples=10, max_error_rate=0.1)
        )
        controller.start()
        for _ in range(20):
            controller.record_result(CANARY_VARIANT, success=True, latency_ms=100.0)

        assert controller.evaluate() == CanaryStatus.RUNNING

    def test_insufficient_samples_no_evaluation(self):
        """测试样本不足时不触发评估"""
        controller = CanaryController(CanaryConfig(name="release_v2", min_samples=20))
        controller.start()
        for _ in range(5):
            controller.record_result(CANARY_VARIANT, success=False, latency_ms=100.0)

        assert controller.evaluate() == CanaryStatus.RUNNING

    def test_auto_rollback_on_high_error_rate(self):
        """测试高错误率触发自动回滚"""
        controller = CanaryController(
            CanaryConfig(name="release_v2", min_samples=20, max_error_rate=0.05)
        )
        controller.start()
        for i in range(20):
            controller.record_result(CANARY_VARIANT, success=i % 2 == 0, latency_ms=100.0)

        assert controller.evaluate() == CanaryStatus.ROLLED_BACK
        assert controller.status == CanaryStatus.ROLLED_BACK

    def test_auto_rollback_on_high_latency(self):
        """测试 P95 延迟超阈值触发自动回滚"""
        controller = CanaryController(
            CanaryConfig(name="release_v2", min_samples=20, max_latency_ms=500.0)
        )
        controller.start()
        for _ in range(20):
            controller.record_result(CANARY_VARIANT, success=True, latency_ms=1000.0)

        assert controller.evaluate() == CanaryStatus.ROLLED_BACK

    def test_record_unknown_variant(self):
        """测试记录未知变体抛出 ValueError"""
        controller = CanaryController(CanaryConfig(name="release_v2"))
        controller.start()
        with pytest.raises(ValueError):
            controller.record_result("unknown", success=True, latency_ms=100.0)

    def test_metrics_summary(self):
        """测试指标摘要"""
        controller = CanaryController(CanaryConfig(name="release_v2"))
        controller.start()
        controller.record_result(CANARY_VARIANT, success=True, latency_ms=100.0)
        controller.record_result(CANARY_VARIANT, success=False, latency_ms=200.0)
        controller.record_result(STABLE_VARIANT, success=True, latency_ms=50.0)

        summary = controller.get_metrics_summary()
        assert summary[CANARY_VARIANT]["total"] == 2.0
        assert summary[CANARY_VARIANT]["error_rate"] == 0.5
        assert summary[STABLE_VARIANT]["total"] == 1.0
