"""确定性兜底层测试

覆盖：规则条件各算子求值、deny 优先、priority 短路、决策链内容、
MoneyAmount Decimal 校验（float 拒绝/精度/非负）、幂等重复拒绝、
DeterministicInterceptor pre/post 双层拦截。
"""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from agent_infra_capability.deterministic import (
    BusinessRule,
    DeterministicInterceptor,
    FinancialValidator,
    InterceptAction,
    MoneyAmount,
    RuleCondition,
    RuleEffect,
    RuleEngine,
    RuleOperator,
)


class TestRuleCondition:
    """规则条件各算子求值测试"""

    def test_eq_ne(self):
        assert RuleCondition(field="a", operator=RuleOperator.EQ, value=1).evaluate({"a": 1})
        assert not RuleCondition(field="a", operator=RuleOperator.EQ, value=1).evaluate({"a": 2})
        assert RuleCondition(field="a", operator=RuleOperator.NE, value=1).evaluate({"a": 2})

    def test_gt_ge_lt_le(self):
        data = {"amount": Decimal("100")}
        assert RuleCondition(
            field="amount", operator=RuleOperator.GT, value=Decimal("99")
        ).evaluate(data)
        assert RuleCondition(
            field="amount", operator=RuleOperator.GE, value=Decimal("100")
        ).evaluate(data)
        assert RuleCondition(
            field="amount", operator=RuleOperator.LT, value=Decimal("101")
        ).evaluate(data)
        assert RuleCondition(
            field="amount", operator=RuleOperator.LE, value=Decimal("100")
        ).evaluate(data)
        assert not RuleCondition(
            field="amount", operator=RuleOperator.GT, value=Decimal("100")
        ).evaluate(data)

    def test_in_not_in(self):
        cond_in = RuleCondition(field="ch", operator=RuleOperator.IN, value=["a", "b"])
        assert cond_in.evaluate({"ch": "a"})
        assert not cond_in.evaluate({"ch": "c"})
        cond_not_in = RuleCondition(field="ch", operator=RuleOperator.NOT_IN, value=["a", "b"])
        assert cond_not_in.evaluate({"ch": "c"})

    def test_regex(self):
        cond = RuleCondition(field="content", operator=RuleOperator.REGEX, value=r"转账|汇款")
        assert cond.evaluate({"content": "帮我转账100元"})
        assert not cond.evaluate({"content": "查询余额"})

    def test_missing_field_returns_false(self):
        cond = RuleCondition(field="not.exist", operator=RuleOperator.EQ, value=1)
        assert not cond.evaluate({"a": 1})

    def test_nested_field_path(self):
        cond = RuleCondition(field="meta.user.level", operator=RuleOperator.EQ, value="vip")
        assert cond.evaluate({"meta": {"user": {"level": "vip"}}})

    def test_incomparable_types_returns_false(self):
        cond = RuleCondition(field="a", operator=RuleOperator.GT, value=10)
        assert not cond.evaluate({"a": "not_a_number"})


class TestRuleEngine:
    """规则引擎测试：deny 优先、priority 短路、决策链"""

    def _deny_rule(self, name: str, priority: int, pattern: str) -> BusinessRule:
        return BusinessRule(
            name=name,
            conditions=[
                RuleCondition(field="content", operator=RuleOperator.REGEX, value=pattern)
            ],
            effect=RuleEffect.DENY,
            priority=priority,
            reason=f"{name} 命中",
        )

    def test_default_allow_when_no_rule_matched(self):
        engine = RuleEngine([self._deny_rule("r1", 1, "转账")])
        decision = engine.evaluate({"content": "查询余额"})
        assert decision.effect is RuleEffect.ALLOW
        assert decision.matched_rules == []
        assert decision.reason == "无规则命中，默认放行"

    def test_deny_takes_priority_over_allow(self):
        allow_rule = BusinessRule(
            name="allow_all",
            conditions=[
                RuleCondition(field="content", operator=RuleOperator.REGEX, value=".*")
            ],
            effect=RuleEffect.ALLOW,
            priority=100,
        )
        engine = RuleEngine([allow_rule, self._deny_rule("deny_transfer", 1, "转账")])
        decision = engine.evaluate({"content": "帮我转账"})
        assert decision.effect is RuleEffect.DENY
        assert decision.matched_rules == ["deny_transfer"]

    def test_priority_short_circuit(self):
        engine = RuleEngine(
            [self._deny_rule("low", 1, "转账"), self._deny_rule("high", 10, "转账")]
        )
        decision = engine.evaluate({"content": "转账"})
        # 高优先级规则先命中并短路，低优先级规则不再求值
        assert decision.matched_rules == ["high"]
        assert len(decision.decision_chain) == 1
        assert decision.decision_chain[0]["rule"] == "high"

    def test_decision_chain_content(self):
        engine = RuleEngine(
            [
                self._deny_rule("deny_transfer", 10, "转账"),
                BusinessRule(
                    name="review_large",
                    conditions=[
                        RuleCondition(field="amount", operator=RuleOperator.GT, value=10000)
                    ],
                    effect=RuleEffect.REVIEW,
                    priority=5,
                    reason="大额转人工",
                ),
            ]
        )
        decision = engine.evaluate({"content": "查询余额", "amount": 20000})
        assert decision.effect is RuleEffect.REVIEW
        assert decision.reason == "大额转人工"
        # 决策链记录了求值顺序与命中情况
        assert [entry["rule"] for entry in decision.decision_chain] == [
            "deny_transfer",
            "review_large",
        ]
        assert decision.decision_chain[0]["matched"] is False
        assert decision.decision_chain[1]["matched"] is True
        assert decision.decision_chain[1]["reason"] == "大额转人工"


class TestMoneyAmount:
    """MoneyAmount Decimal 校验测试"""

    def test_accepts_str_int_decimal(self):
        assert MoneyAmount(amount="100.50").amount == Decimal("100.50")
        assert MoneyAmount(amount=100).amount == Decimal("100")
        assert MoneyAmount(amount=Decimal("0.01")).amount == Decimal("0.01")

    def test_rejects_float(self):
        with pytest.raises(ValidationError, match="float"):
            MoneyAmount(amount=100.5)

    def test_rejects_precision_over_two(self):
        with pytest.raises(ValidationError, match="精度"):
            MoneyAmount(amount="100.123")

    def test_rejects_negative(self):
        with pytest.raises(ValidationError, match="负数"):
            MoneyAmount(amount="-1")

    def test_rejects_invalid_string(self):
        with pytest.raises(ValidationError):
            MoneyAmount(amount="abc")

    def test_rejects_nan(self):
        with pytest.raises(ValidationError):
            MoneyAmount(amount="NaN")


class TestFinancialValidator:
    """金融校验器测试：区间校验与幂等检查"""

    def test_amount_range(self):
        validator = FinancialValidator(
            min_amount=Decimal("1"), max_amount=Decimal("10000")
        )
        ok, _ = validator.validate_amount_range(MoneyAmount(amount="100"))
        assert ok
        ok, reason = validator.validate_amount_range(MoneyAmount(amount="0.5"))
        assert not ok
        assert "低于下限" in reason
        ok, reason = validator.validate_amount_range(MoneyAmount(amount="10001"))
        assert not ok
        assert "超过上限" in reason

    def test_idempotency_duplicate_rejected(self):
        validator = FinancialValidator()
        ok, _ = validator.check_idempotency("corr-001")
        assert ok
        ok, reason = validator.check_idempotency("corr-001")
        assert not ok
        assert "重复请求" in reason
        # 不同 correlation_id 不受影响
        ok, _ = validator.check_idempotency("corr-002")
        assert ok

    def test_reset_idempotency(self):
        validator = FinancialValidator()
        validator.check_idempotency("corr-001")
        validator.reset_idempotency()
        ok, _ = validator.check_idempotency("corr-001")
        assert ok


class TestDeterministicInterceptor:
    """双层拦截器测试"""

    def _make_interceptor(self) -> DeterministicInterceptor:
        pre_engine = RuleEngine(
            [
                BusinessRule(
                    name="deny_transfer",
                    conditions=[
                        RuleCondition(
                            field="content", operator=RuleOperator.REGEX, value="转账"
                        )
                    ],
                    effect=RuleEffect.DENY,
                    priority=10,
                    reason="转账操作禁止 AI 自动处理",
                ),
                BusinessRule(
                    name="review_complaint",
                    conditions=[
                        RuleCondition(
                            field="content", operator=RuleOperator.REGEX, value="投诉"
                        )
                    ],
                    effect=RuleEffect.REVIEW,
                    priority=5,
                    reason="投诉转人工",
                ),
            ]
        )
        post_engine = RuleEngine(
            [
                BusinessRule(
                    name="deny_guarantee",
                    conditions=[
                        RuleCondition(
                            field="output", operator=RuleOperator.REGEX, value="保证收益"
                        )
                    ],
                    effect=RuleEffect.DENY,
                    priority=10,
                    reason="禁止承诺保证收益",
                )
            ]
        )
        return DeterministicInterceptor(
            pre_engine=pre_engine,
            post_engine=post_engine,
            fallback_response="已启用兜底响应",
        )

    async def test_pre_check_deny(self):
        interceptor = self._make_interceptor()
        decision = await interceptor.pre_check({"content": "帮我转账100元"})
        assert decision.action is InterceptAction.DENY
        assert decision.fallback_response == "已启用兜底响应"
        assert decision.reason == "转账操作禁止 AI 自动处理"
        assert any(entry["rule"] == "deny_transfer" for entry in decision.decision_chain)

    async def test_pre_check_review(self):
        interceptor = self._make_interceptor()
        decision = await interceptor.pre_check({"content": "我要投诉"})
        assert decision.action is InterceptAction.REVIEW
        assert decision.fallback_response is None

    async def test_pre_check_allow(self):
        interceptor = self._make_interceptor()
        decision = await interceptor.pre_check({"content": "查询余额"})
        assert decision.action is InterceptAction.ALLOW

    async def test_post_check_fallback(self):
        interceptor = self._make_interceptor()
        decision = await interceptor.post_check("本产品保证收益10%")
        assert decision.action is InterceptAction.FALLBACK
        assert decision.fallback_response == "已启用兜底响应"
        assert decision.reason == "禁止承诺保证收益"
        assert any(entry["matched"] for entry in decision.decision_chain)

    async def test_post_check_allow(self):
        interceptor = self._make_interceptor()
        decision = await interceptor.post_check("投资有风险，收益不确定")
        assert decision.action is InterceptAction.ALLOW
        assert decision.fallback_response is None
