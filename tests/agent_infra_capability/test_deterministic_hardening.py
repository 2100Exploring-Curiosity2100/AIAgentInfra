"""确定性兜底层加固测试

覆盖：REGEX 算子的 ReDoS 静态防护（危险 pattern / 超长 pattern / 非法语法在构造阶段
拒绝，合法 pattern 不受影响）、超长被匹配文本截断后仍正常求值、
FinancialValidator 幂等记录的容量上限与 FIFO 淘汰。
"""

import pytest
from pydantic import ValidationError

from agent_infra_capability.deterministic import (
    BusinessRule,
    FinancialValidator,
    RuleCondition,
    RuleEffect,
    RuleEngine,
    RuleOperator,
)
from agent_infra_capability.deterministic.rules import (
    MAX_REGEX_INPUT_LENGTH,
    MAX_REGEX_PATTERN_LENGTH,
)


class TestRegexReDoSGuard:
    """REGEX 算子的正则静态安全检查"""

    @pytest.mark.parametrize(
        "pattern",
        [
            "(a+)+",
            "(a*)*",
            "(a+)*",
            "(a*)+",
            "(.*){10}",
            "(x+|y)+",
            "(?:a+)+",
            "((a)*)*",
            "(a{2,}){3,}",
        ],
    )
    def test_rejects_nested_quantifier_patterns(self, pattern):
        """嵌套量词等回溯风险 pattern 在规则构造时即被拒绝"""
        with pytest.raises(ValidationError, match="嵌套量词"):
            RuleCondition(field="content", operator=RuleOperator.REGEX, value=pattern)

    def test_rejects_over_length_pattern(self):
        """超过长度上限的 pattern 被拒绝"""
        pattern = "a" * (MAX_REGEX_PATTERN_LENGTH + 1)
        with pytest.raises(ValidationError, match="超过上限"):
            RuleCondition(field="content", operator=RuleOperator.REGEX, value=pattern)

    def test_accepts_pattern_at_length_boundary(self):
        """恰好等于长度上限的 pattern 允许通过（边界不误杀）"""
        pattern = "a" * MAX_REGEX_PATTERN_LENGTH
        cond = RuleCondition(field="content", operator=RuleOperator.REGEX, value=pattern)
        assert cond.evaluate({"content": "a" * MAX_REGEX_PATTERN_LENGTH})

    def test_rejects_invalid_regex_syntax(self):
        """语法非法的正则在构造阶段即被拒绝"""
        with pytest.raises(ValidationError, match="语法非法"):
            RuleCondition(field="content", operator=RuleOperator.REGEX, value="(unclosed")

    @pytest.mark.parametrize(
        ("pattern", "text"),
        [
            (r"转账|汇款", "帮我转账100元"),
            (".*", "任意内容"),
            (r"^\d{3}-\d{4}$", "123-4567"),
            (r"(转账)+", "转账"),
            (r"a\+b", "a+b"),
            (r"[0-9]+元", "100元"),
        ],
    )
    def test_accepts_safe_patterns(self, pattern, text):
        """常规安全 pattern（含被转义的量词字面量）不受防护影响"""
        cond = RuleCondition(field="content", operator=RuleOperator.REGEX, value=pattern)
        assert cond.evaluate({"content": text})

    def test_non_regex_operator_pattern_not_validated(self):
        """非 REGEX 算子的 value 不做正则检查（防护不越界）"""
        cond = RuleCondition(field="content", operator=RuleOperator.EQ, value="(a+)+")
        assert cond.evaluate({"content": "(a+)+"})


class TestRegexInputTruncation:
    """被匹配文本长度上限"""

    def test_over_length_text_truncated_but_still_evaluates(self):
        """超长文本截断后仍正常求值：截断范围内命中则匹配"""
        cond = RuleCondition(field="content", operator=RuleOperator.REGEX, value="转账")
        text = "转账" + "填充" * MAX_REGEX_INPUT_LENGTH
        assert cond.evaluate({"content": text})

    def test_match_beyond_truncation_boundary_not_matched(self):
        """超出截断边界的内容不参与匹配（安全默认：按不匹配处理）"""
        cond = RuleCondition(field="content", operator=RuleOperator.REGEX, value="尾部标记")
        text = "a" * (MAX_REGEX_INPUT_LENGTH + 10) + "尾部标记"
        assert not cond.evaluate({"content": text})

    def test_engine_evaluates_long_text_without_error(self):
        """规则引擎对超长输入正常给出决策，不抛异常"""
        engine = RuleEngine(
            [
                BusinessRule(
                    name="deny_transfer",
                    conditions=[
                        RuleCondition(
                            field="content", operator=RuleOperator.REGEX, value="转账"
                        )
                    ],
                    effect=RuleEffect.DENY,
                    reason="命中转账关键词",
                )
            ]
        )
        decision = engine.evaluate({"content": "转账" + "x" * (MAX_REGEX_INPUT_LENGTH * 2)})
        assert decision.effect is RuleEffect.DENY


class TestIdempotencyCapacity:
    """FinancialValidator 幂等记录容量上限与 FIFO 淘汰"""

    def test_fifo_eviction_when_capacity_exceeded(self):
        validator = FinancialValidator(max_tracked=3)
        assert validator.max_tracked == 3
        for cid in ["c1", "c2", "c3"]:
            assert validator.check_idempotency(cid)[0] is True
        # 容量内的 id 仍受幂等保护
        assert validator.check_idempotency("c2")[0] is False
        # 写入第 4 个 id 触发淘汰最老的 c1
        assert validator.check_idempotency("c4")[0] is True
        assert validator.check_idempotency("c1")[0] is True
        # 未被淘汰的 c3/c4 仍被识别为重复
        assert validator.check_idempotency("c3")[0] is False
        assert validator.check_idempotency("c4")[0] is False

    def test_capacity_never_exceeds_limit(self):
        validator = FinancialValidator(max_tracked=5)
        for i in range(50):
            validator.check_idempotency(f"c{i}")
        assert len(validator._seen_correlation_ids) == 5

    def test_default_capacity_and_invalid_capacity(self):
        assert FinancialValidator().max_tracked == 10000
        with pytest.raises(ValueError, match="max_tracked"):
            FinancialValidator(max_tracked=0)
