"""确定性双层拦截器模块

提供 AI 调用前置规则校验（pre_check）与 AI 输出后置确定性复核
（post_check），复核不通过时返回确定性兜底响应。
"""

from enum import Enum
from typing import TYPE_CHECKING, Any

import structlog
from pydantic import BaseModel, Field

from .rules import RuleDecision, RuleEffect, RuleEngine

if TYPE_CHECKING:
    from ..compliance.audit import AuditLogger

logger = structlog.get_logger(__name__)

_DEFAULT_FALLBACK_RESPONSE = "该请求无法由 AI 自动处理，已启用确定性兜底响应，请联系人工客服。"


class InterceptAction(str, Enum):
    """拦截决策动作"""

    ALLOW = "allow"
    DENY = "deny"
    REVIEW = "review"
    FALLBACK = "fallback"


class InterceptDecision(BaseModel):
    """拦截决策结果"""

    action: InterceptAction = Field(description="拦截动作")
    decision_chain: list[dict[str, Any]] = Field(
        default_factory=list, description="决策链（供审计）"
    )
    reason: str = Field(default="", description="决策原因")
    fallback_response: str | None = Field(default=None, description="确定性兜底响应文本")


class DeterministicInterceptor:
    """确定性双层拦截器

    pre_check：AI 调用前基于规则引擎校验请求（拒绝/放行/转人工）；
    post_check：AI 输出后确定性复核，不通过则给出确定性兜底响应。
    """

    def __init__(
        self,
        pre_engine: RuleEngine | None = None,
        post_engine: RuleEngine | None = None,
        fallback_response: str = _DEFAULT_FALLBACK_RESPONSE,
        audit_logger: "AuditLogger | None" = None,
    ):
        self._pre_engine = pre_engine or RuleEngine()
        self._post_engine = post_engine or RuleEngine()
        self._fallback_response = fallback_response
        self._audit_logger = audit_logger
        self._logger = logger.bind(component="DeterministicInterceptor")

    async def _audit(self, action: str, resource: str, decision: "InterceptDecision") -> None:
        """决策产出后写入审计日志（未注入 audit_logger 时为空操作）"""
        if self._audit_logger is None:
            return
        await self._audit_logger.log(
            actor="DeterministicInterceptor",
            action=action,
            resource=resource,
            result=decision.action.value,
            decision_chain=decision.decision_chain,
        )

    @staticmethod
    def _effect_to_action(effect: RuleEffect) -> InterceptAction:
        """将规则效果映射为前置拦截动作"""
        if effect is RuleEffect.DENY:
            return InterceptAction.DENY
        if effect in (RuleEffect.REVIEW, RuleEffect.QUEUE):
            return InterceptAction.REVIEW
        return InterceptAction.ALLOW

    async def pre_check(self, request: dict[str, Any]) -> InterceptDecision:
        """AI 调用前的确定性规则校验：拒绝/放行/转人工"""
        decision: RuleDecision = self._pre_engine.evaluate(request)
        action = self._effect_to_action(decision.effect)
        if action is not InterceptAction.ALLOW:
            self._logger.warning(
                "前置校验拦截请求",
                action=action.value,
                matched_rules=decision.matched_rules,
                reason=decision.reason,
            )
        intercept = InterceptDecision(
            action=action,
            decision_chain=decision.decision_chain,
            reason=decision.reason,
            fallback_response=(
                self._fallback_response if action is InterceptAction.DENY else None
            ),
        )
        await self._audit("pre_check", "ai_request", intercept)
        return intercept

    async def post_check(self, ai_output: str | dict[str, Any]) -> InterceptDecision:
        """AI 输出后的确定性复核，不通过则给出确定性兜底响应"""
        data: dict[str, Any] = (
            ai_output if isinstance(ai_output, dict) else {"output": ai_output}
        )
        decision = self._post_engine.evaluate(data)
        if decision.effect is RuleEffect.ALLOW:
            intercept = InterceptDecision(
                action=InterceptAction.ALLOW,
                decision_chain=decision.decision_chain,
                reason=decision.reason,
            )
        else:
            self._logger.warning(
                "后置复核不通过，启用确定性兜底响应",
                matched_rules=decision.matched_rules,
                reason=decision.reason,
            )
            intercept = InterceptDecision(
                action=InterceptAction.FALLBACK,
                decision_chain=decision.decision_chain,
                reason=decision.reason,
                fallback_response=self._fallback_response,
            )
        await self._audit("post_check", "ai_output", intercept)
        return intercept
