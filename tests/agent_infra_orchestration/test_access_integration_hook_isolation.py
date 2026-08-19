"""OrchestrationService 安全钩子异常隔离测试

覆盖：pre_check / check_outbound / post_check 三处防护层内部异常时，
消息处理仍成功返回（安全默认：pre_check 异常按放行、check_outbound 异常保留原响应、
post_check 异常按通过），且异常隔离互不影响其余钩子。
"""

from typing import Any
from uuid import uuid4

from agent_infra_access.models import Message, MessageRole
from agent_infra_orchestration.access_integration import OrchestrationService


def _make_message(content: str = "你好") -> Message:
    return Message(
        session_id=uuid4(),
        role=MessageRole.USER,
        content=content,
        metadata={},
    )


class _Decision:
    """最小决策对象，模拟 DeterministicInterceptor 的返回结构"""

    def __init__(
        self,
        action: str = "allow",
        reason: str = "",
        fallback_response: str = "兜底响应",
    ) -> None:
        self.action = action
        self.reason = reason
        self.fallback_response = fallback_response
        self.decision_chain: list[dict[str, Any]] = []


class _OutboundResult:
    """最小出向围栏结果对象"""

    def __init__(self, text: str, allowed: bool = True) -> None:
        self.text = text
        self.allowed = allowed
        self.violations: list[str] = []


class _BrokenInterceptor:
    """pre_check / post_check 均抛异常的 stub 拦截器"""

    async def pre_check(self, payload: dict[str, Any]) -> _Decision:
        raise RuntimeError("pre_check 内部故障")

    async def post_check(self, output: str) -> _Decision:
        raise RuntimeError("post_check 内部故障")


class _BrokenPreCheckInterceptor:
    """仅 pre_check 抛异常，post_check 正常返回 fallback"""

    async def pre_check(self, payload: dict[str, Any]) -> _Decision:
        raise ValueError("规则引擎配置损坏")

    async def post_check(self, output: str) -> _Decision:
        return _Decision(action="fallback", reason="输出复核不通过")


class _MalformedDecisionInterceptor:
    """返回缺失 action 属性的对象，触发 AttributeError"""

    async def pre_check(self, payload: dict[str, Any]) -> object:
        return object()

    async def post_check(self, output: str) -> object:
        return object()


class _BrokenGuardrails:
    """check_outbound 抛异常的 stub 围栏"""

    async def check_outbound(self, text: str) -> _OutboundResult:
        raise RuntimeError("围栏模型加载失败")


class _SanitizingGuardrails:
    """正常工作的 stub 围栏：替换输出内容"""

    async def check_outbound(self, text: str) -> _OutboundResult:
        return _OutboundResult(text="已净化输出")


class TestInterceptorExceptionIsolation:
    """拦截器异常不得影响整体处理"""

    async def test_pre_and_post_check_exceptions_still_return_response(self):
        service = OrchestrationService(
            use_agent_layer=False, interceptor=_BrokenInterceptor()
        )
        response = await service.process_message(_make_message(), "agent", {"k": "v"})
        assert response.role == MessageRole.ASSISTANT
        assert "Orchestration Layer" in response.content
        assert response.metadata["agent_id"] == "agent"
        assert response.metadata["k"] == "v"
        # 异常时按放行/通过处理，不写入拦截相关元数据
        assert "intercepted" not in response.metadata
        assert "post_check_action" not in response.metadata

    async def test_pre_check_exception_does_not_disable_post_check(self):
        """pre_check 异常按放行，但 post_check 的正常兜底仍生效（隔离互不影响）"""
        service = OrchestrationService(
            use_agent_layer=False, interceptor=_BrokenPreCheckInterceptor()
        )
        response = await service.process_message(_make_message(), "agent", {})
        assert response.content == "兜底响应"
        assert response.metadata["post_check_action"] == "fallback"
        assert "intercepted" not in response.metadata

    async def test_malformed_decision_object_treated_as_pass(self):
        """决策对象结构异常（AttributeError）时按放行/通过处理"""
        service = OrchestrationService(
            use_agent_layer=False, interceptor=_MalformedDecisionInterceptor()
        )
        response = await service.process_message(_make_message(), "agent", {})
        assert "Orchestration Layer" in response.content
        assert "intercepted" not in response.metadata
        assert "post_check_action" not in response.metadata


class TestGuardrailsExceptionIsolation:
    """安全围栏异常不得影响整体处理"""

    async def test_check_outbound_exception_keeps_original_response(self):
        service = OrchestrationService(
            use_agent_layer=False, guardrails=_BrokenGuardrails()
        )
        response = await service.process_message(_make_message(), "agent", {})
        assert "Orchestration Layer" in response.content
        assert "guardrail_blocked" not in response.metadata
        assert "guardrail_violations" not in response.metadata

    async def test_guardrails_exception_does_not_disable_interceptor(self):
        """围栏异常保留原响应，后置复核仍照常执行"""
        service = OrchestrationService(
            use_agent_layer=False,
            interceptor=_BrokenPreCheckInterceptor(),
            guardrails=_BrokenGuardrails(),
        )
        response = await service.process_message(_make_message(), "agent", {})
        assert response.content == "兜底响应"
        assert response.metadata["post_check_action"] == "fallback"

    async def test_all_hooks_failing_still_succeeds(self):
        service = OrchestrationService(
            use_agent_layer=False,
            interceptor=_BrokenInterceptor(),
            guardrails=_BrokenGuardrails(),
        )
        response = await service.process_message(_make_message("帮我转账100元"), "agent", {})
        assert response.role == MessageRole.ASSISTANT
        assert "Orchestration Layer" in response.content

    async def test_working_guardrails_still_applied(self):
        """异常隔离不改变正常围栏的净化行为"""
        service = OrchestrationService(
            use_agent_layer=False, guardrails=_SanitizingGuardrails()
        )
        response = await service.process_message(_make_message(), "agent", {})
        assert response.content == "已净化输出"
