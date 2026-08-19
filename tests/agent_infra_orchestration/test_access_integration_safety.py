"""OrchestrationService 安全钩子集成测试

覆盖：不传 interceptor/guardrails 时行为与改动前完全一致；
传入时 pre_check 拦截短路、出向围栏净化/拦截、post_check 兜底替换。
"""

from uuid import uuid4

from agent_infra_access.models import Message, MessageRole
from agent_infra_capability.deterministic import (
    BusinessRule,
    DeterministicInterceptor,
    RuleCondition,
    RuleEffect,
    RuleEngine,
    RuleOperator,
)
from agent_infra_capability.guardrails import (
    ComplianceChecker,
    ComplianceRule,
    GuardrailConfig,
    GuardrailMode,
    GuardrailPipeline,
)
from agent_infra_orchestration.access_integration import OrchestrationService


def _make_message(content: str) -> Message:
    return Message(
        session_id=uuid4(),
        role=MessageRole.USER,
        content=content,
        metadata={},
    )


def _make_interceptor() -> DeterministicInterceptor:
    pre_engine = RuleEngine(
        [
            BusinessRule(
                name="deny_transfer",
                conditions=[
                    RuleCondition(field="content", operator=RuleOperator.REGEX, value="转账")
                ],
                effect=RuleEffect.DENY,
                priority=10,
                reason="转账禁止 AI 自动处理",
            ),
            BusinessRule(
                name="review_complaint",
                conditions=[
                    RuleCondition(field="content", operator=RuleOperator.REGEX, value="投诉")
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
                name="deny_orchestration_echo",
                conditions=[
                    RuleCondition(
                        field="output", operator=RuleOperator.REGEX, value="Orchestration"
                    )
                ],
                effect=RuleEffect.DENY,
                priority=10,
                reason="输出复核不通过",
            )
        ]
    )
    return DeterministicInterceptor(
        pre_engine=pre_engine,
        post_engine=post_engine,
        fallback_response="确定性兜底响应",
    )


class TestWithoutSafetyHooks:
    """不传新参数时行为与改动前完全一致"""

    async def test_default_behavior_unchanged(self):
        service = OrchestrationService(use_agent_layer=False)
        message = _make_message("Hello, can you help me?")
        response = await service.process_message(message, "test_agent", {"k": "v"})
        assert response.role == MessageRole.ASSISTANT
        assert "Orchestration Layer" in response.content
        assert response.metadata["agent_id"] == "test_agent"
        assert response.metadata["k"] == "v"
        # 未注入安全钩子时不应出现拦截相关元数据
        assert "intercepted" not in response.metadata
        assert "guardrail_blocked" not in response.metadata
        assert "post_check_action" not in response.metadata

    async def test_sensitive_content_not_intercepted_by_default(self):
        service = OrchestrationService(use_agent_layer=False)
        response = await service.process_message(_make_message("帮我转账100元"), "agent", {})
        assert "Orchestration Layer" in response.content
        assert "intercepted" not in response.metadata


class TestWithInterceptor:
    """注入 interceptor 后的双层拦截行为"""

    async def test_pre_check_deny_short_circuits(self):
        service = OrchestrationService(
            use_agent_layer=False, interceptor=_make_interceptor()
        )
        response = await service.process_message(_make_message("帮我转账100元"), "agent", {})
        assert response.content == "确定性兜底响应"
        assert response.metadata["intercepted"] is True
        assert response.metadata["intercept_action"] == "deny"
        assert response.metadata["intercept_reason"] == "转账禁止 AI 自动处理"
        assert any(
            entry["rule"] == "deny_transfer" and entry["matched"]
            for entry in response.metadata["decision_chain"]
        )

    async def test_pre_check_review_returns_manual_notice(self):
        service = OrchestrationService(
            use_agent_layer=False, interceptor=_make_interceptor()
        )
        response = await service.process_message(_make_message("我要投诉"), "agent", {})
        assert response.metadata["intercept_action"] == "review"
        assert "人工" in response.content

    async def test_post_check_replaces_with_fallback(self):
        # 工作流默认输出包含 "Orchestration"，会命中后置复核规则
        service = OrchestrationService(
            use_agent_layer=False, interceptor=_make_interceptor()
        )
        response = await service.process_message(_make_message("查询余额"), "agent", {})
        assert response.content == "确定性兜底响应"
        assert response.metadata["post_check_action"] == "fallback"
        assert response.metadata["decision_chain"]


class TestWithGuardrails:
    """注入 guardrails 后的出向围栏行为"""

    def _strict_guardrails(self) -> GuardrailPipeline:
        checker = ComplianceChecker(
            [
                ComplianceRule(
                    name="no_orchestration_leak",
                    action_pattern="outbound",
                    forbidden_patterns=[r"Orchestration"],
                )
            ]
        )
        return GuardrailPipeline(
            config=GuardrailConfig(mode=GuardrailMode.STRICT),
            compliance_checker=checker,
        )

    async def test_strict_guardrails_block_outbound(self):
        service = OrchestrationService(
            use_agent_layer=False, guardrails=self._strict_guardrails()
        )
        response = await service.process_message(_make_message("你好"), "agent", {})
        assert response.content == "响应内容未通过安全审查，已被拦截。"
        assert response.metadata["guardrail_blocked"] is True
        assert any(
            v == "compliance:no_orchestration_leak"
            for v in response.metadata["guardrail_violations"]
        )

    async def test_moderate_guardrails_pass_through(self):
        service = OrchestrationService(
            use_agent_layer=False,
            guardrails=GuardrailPipeline(
                config=GuardrailConfig(mode=GuardrailMode.MODERATE)
            ),
        )
        response = await service.process_message(_make_message("你好"), "agent", {})
        assert "Orchestration Layer" in response.content
        assert "guardrail_blocked" not in response.metadata
