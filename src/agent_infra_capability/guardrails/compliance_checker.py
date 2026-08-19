"""合规审查模块

提供合规规则模型（支持从 dict 结构加载规则集）与合规审查器，
对动作与数据进行确定性合规检查。
"""

import re
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class ComplianceRule(BaseModel):
    """合规规则模型"""

    name: str = Field(description="规则名称（唯一标识）")
    action_pattern: str = Field(default=".*", description="适用动作的正则（匹配才生效）")
    forbidden_patterns: list[str] = Field(
        default_factory=list, description="数据文本中禁止出现的正则模式"
    )
    required_fields: list[str] = Field(default_factory=list, description="数据中必须存在的字段")
    severity: str = Field(default="high", description="违规严重级别（low/medium/high）")
    description: str = Field(default="", description="规则说明")

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ComplianceRule":
        """从 dict 结构加载单条规则"""
        return cls.model_validate(raw)

    @classmethod
    def load_rules(cls, raw_rules: list[dict[str, Any]]) -> list["ComplianceRule"]:
        """从 dict 结构批量加载规则集"""
        return [cls.from_dict(raw) for raw in raw_rules]


class ComplianceViolation(BaseModel):
    """单条合规违规记录"""

    rule_name: str = Field(description="违反的规则名")
    severity: str = Field(description="违规严重级别")
    detail: str = Field(description="违规详情")


class ComplianceResult(BaseModel):
    """合规审查结果"""

    compliant: bool = Field(default=True, description="是否合规")
    violations: list[ComplianceViolation] = Field(
        default_factory=list, description="违规记录列表"
    )


class ComplianceChecker:
    """合规审查器

    对（动作, 数据）执行确定性合规检查：动作匹配的规则逐条校验
    必填字段与禁止模式，汇总所有违规记录。
    """

    def __init__(self, rules: list[ComplianceRule] | None = None):
        self._rules: list[ComplianceRule] = list(rules) if rules else []
        self._logger = logger.bind(component="ComplianceChecker")

    def add_rule(self, rule: ComplianceRule) -> None:
        """添加合规规则"""
        self._rules.append(rule)

    def load_rules(self, raw_rules: list[dict[str, Any]]) -> None:
        """从 dict 结构批量加载并追加规则集"""
        self._rules.extend(ComplianceRule.load_rules(raw_rules))

    def check(self, action: str, data: dict[str, Any]) -> ComplianceResult:
        """对动作与数据进行合规审查"""
        violations: list[ComplianceViolation] = []
        data_text = self._serialize(data)
        for rule in self._rules:
            if not re.fullmatch(rule.action_pattern, action):
                continue
            for field_name in rule.required_fields:
                if field_name not in data:
                    violations.append(
                        ComplianceViolation(
                            rule_name=rule.name,
                            severity=rule.severity,
                            detail=f"缺少必填字段: {field_name}",
                        )
                    )
            for pattern in rule.forbidden_patterns:
                if re.search(pattern, data_text, re.IGNORECASE):
                    violations.append(
                        ComplianceViolation(
                            rule_name=rule.name,
                            severity=rule.severity,
                            detail=f"命中禁止模式: {pattern}",
                        )
                    )
        if violations:
            self._logger.warning(
                "合规审查发现违规",
                action=action,
                violation_count=len(violations),
                rules=[v.rule_name for v in violations],
            )
        return ComplianceResult(compliant=not violations, violations=violations)

    @staticmethod
    def _serialize(data: dict[str, Any]) -> str:
        """将数据序列化为可匹配的文本"""
        return " ".join(f"{key}={value}" for key, value in data.items())
