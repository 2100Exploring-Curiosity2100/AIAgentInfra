"""AI 安全围栏统一门面模块

提供 GuardrailPipeline 统一门面：入向注入检测、出向输出过滤与合规审查；
支持 strict（拦截）/moderate（记录不拦截）/permissive（关闭）三种模式。
"""

from enum import Enum
from typing import TYPE_CHECKING, Any

import structlog
from pydantic import BaseModel, Field

from .compliance_checker import ComplianceChecker
from .injection_detector import InjectionDetector, PatternInjectionDetector
from .output_filter import FilterPipeline, PIIFilter

if TYPE_CHECKING:
    from ..compliance.audit import AuditLogger

logger = structlog.get_logger(__name__)


class GuardrailMode(str, Enum):
    """安全围栏工作模式"""

    STRICT = "strict"
    MODERATE = "moderate"
    PERMISSIVE = "permissive"


class GuardrailConfig(BaseModel):
    """安全围栏配置"""

    mode: GuardrailMode = Field(
        default=GuardrailMode.MODERATE,
        description="工作模式：strict=拦截，moderate=记录不拦截，permissive=关闭",
    )


class GuardrailCheckResult(BaseModel):
    """安全围栏检查结果"""

    allowed: bool = Field(default=True, description="是否放行")
    text: str = Field(description="处理后的文本（出向为净化后文本）")
    violations: list[str] = Field(default_factory=list, description="命中的违规项列表")
    details: dict[str, Any] = Field(default_factory=dict, description="检查详情（供审计）")


class GuardrailPipeline:
    """AI 安全围栏统一门面

    入向 check_inbound：注入检测；
    出向 check_outbound：输出过滤（PII 脱敏等）→ 合规审查。
    strict 模式检出即拦截，moderate 模式仅记录，permissive 模式关闭检查。
    """

    def __init__(
        self,
        config: GuardrailConfig | None = None,
        injection_detector: InjectionDetector | None = None,
        filter_pipeline: FilterPipeline | None = None,
        compliance_checker: ComplianceChecker | None = None,
        audit_logger: "AuditLogger | None" = None,
    ):
        self._config = config or GuardrailConfig()
        self._injection_detector = injection_detector or PatternInjectionDetector()
        self._filter_pipeline = filter_pipeline or FilterPipeline([PIIFilter()])
        self._compliance_checker = compliance_checker or ComplianceChecker()
        self._audit_logger = audit_logger
        self._logger = logger.bind(component="GuardrailPipeline", mode=self._config.mode.value)

    async def _audit(self, action: str, result: GuardrailCheckResult) -> None:
        """检查结果写入审计日志（未注入 audit_logger 时为空操作）"""
        if self._audit_logger is None:
            return
        await self._audit_logger.log(
            actor="GuardrailPipeline",
            action=action,
            resource="text",
            result="allow" if result.allowed else "deny",
            decision_chain=[{"violations": result.violations, "details": result.details}],
        )

    @property
    def mode(self) -> GuardrailMode:
        """当前工作模式"""
        return self._config.mode

    async def check_inbound(self, text: str) -> GuardrailCheckResult:
        """入向检查：提示注入检测（结果可选写入审计）"""
        result = await self._inbound_check(text)
        await self._audit("check_inbound", result)
        return result

    async def _inbound_check(self, text: str) -> GuardrailCheckResult:
        """入向检查实现：提示注入检测"""
        if self._config.mode is GuardrailMode.PERMISSIVE:
            return GuardrailCheckResult(allowed=True, text=text)
        detection = await self._injection_detector.detect(text)
        if not detection.detected:
            return GuardrailCheckResult(allowed=True, text=text)
        violations = [f"injection:{rule}" for rule in detection.matched_rules]
        details: dict[str, Any] = {"confidence": detection.confidence}
        if self._config.mode is GuardrailMode.STRICT:
            self._logger.warning("入向注入检测命中，strict 模式拦截", violations=violations)
            return GuardrailCheckResult(
                allowed=False, text=text, violations=violations, details=details
            )
        self._logger.warning("入向注入检测命中，moderate 模式仅记录", violations=violations)
        return GuardrailCheckResult(allowed=True, text=text, violations=violations, details=details)

    async def check_outbound(self, text: str) -> GuardrailCheckResult:
        """出向检查：输出过滤（净化/脱敏）→ 合规审查（结果可选写入审计）"""
        result = await self._outbound_check(text)
        await self._audit("check_outbound", result)
        return result

    async def _outbound_check(self, text: str) -> GuardrailCheckResult:
        """出向检查实现：输出过滤（净化/脱敏）→ 合规审查"""
        if self._config.mode is GuardrailMode.PERMISSIVE:
            return GuardrailCheckResult(allowed=True, text=text)
        filter_result = await self._filter_pipeline.run(text)
        violations = [
            f"filter:{action.filter_name}:{action.rule}" for action in filter_result.actions
        ]
        compliance = self._compliance_checker.check("outbound", {"text": filter_result.text})
        violations.extend(f"compliance:{v.rule_name}" for v in compliance.violations)
        details: dict[str, Any] = {
            "filter_actions": [action.model_dump() for action in filter_result.actions],
            "compliance_violations": [v.model_dump() for v in compliance.violations],
        }
        if not compliance.compliant and self._config.mode is GuardrailMode.STRICT:
            self._logger.warning("出向合规审查未通过，strict 模式拦截", violations=violations)
            return GuardrailCheckResult(
                allowed=False, text=filter_result.text, violations=violations, details=details
            )
        if violations:
            self._logger.info("出向检查完成（含净化/记录项）", violations=violations)
        return GuardrailCheckResult(
            allowed=True, text=filter_result.text, violations=violations, details=details
        )
