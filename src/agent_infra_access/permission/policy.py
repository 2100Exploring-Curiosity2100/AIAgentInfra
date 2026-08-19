"""策略引擎模块

提供基于规则的细粒度访问策略控制：
- 资源/操作支持 '*' 全通配与前缀通配（如 "session:*"）
- 条件键值等值匹配（全部匹配才命中）
- deny 优先语义：命中规则中存在 DENY 则最终 DENY
- 无命中规则时返回默认效果（default_effect，默认 ALLOW 保证向后兼容）
"""
from enum import Enum
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class PolicyEffect(str, Enum):
    """策略效果枚举"""
    ALLOW = "allow"
    DENY = "deny"


class PolicyRule(BaseModel):
    """策略规则模型"""
    name: str = Field(..., description="规则名称（唯一标识）")
    resource: str = Field(
        ..., description="资源匹配模式，支持 '*' 全通配与前缀通配（如 'session:*'）"
    )
    action: str = Field(..., description="操作匹配模式，支持通配")
    effect: PolicyEffect = Field(..., description="策略效果（允许/拒绝）")
    conditions: dict[str, Any] = Field(
        default_factory=dict, description="条件键值等值匹配上下文，全部匹配才命中"
    )
    priority: int = Field(0, description="规则优先级，数值越大越优先")


class PolicyEngine:
    """策略引擎

    收集所有命中的规则并按 deny 优先语义求值：
    - 存在 DENY 命中 -> DENY
    - 仅有 ALLOW 命中 -> ALLOW
    - 无命中 -> default_effect
    """

    def __init__(self, default_effect: PolicyEffect = PolicyEffect.ALLOW) -> None:
        self._rules: dict[str, PolicyRule] = {}
        self._default_effect = default_effect

    @property
    def default_effect(self) -> PolicyEffect:
        """默认效果"""
        return self._default_effect

    def add_rule(self, rule: PolicyRule) -> None:
        """添加策略规则

        Args:
            rule: 策略规则
        """
        self._rules[rule.name] = rule
        logger.info("策略规则已添加", rule=rule.name, effect=rule.effect.value)

    def remove_rule(self, name: str) -> None:
        """移除策略规则

        Args:
            name: 规则名称
        """
        if name in self._rules:
            del self._rules[name]
            logger.info("策略规则已移除", rule=name)

    def list_rules(self) -> list[PolicyRule]:
        """列出所有策略规则（按优先级降序）

        Returns:
            策略规则列表
        """
        return sorted(self._rules.values(), key=lambda r: -r.priority)

    @staticmethod
    def _match_pattern(pattern: str, value: str) -> bool:
        """通配符匹配：'*' 匹配一切；以 '*' 结尾为前缀匹配；否则精确匹配"""
        if pattern == "*":
            return True
        if pattern.endswith("*"):
            return value.startswith(pattern[:-1])
        return pattern == value

    @staticmethod
    def _match_conditions(rule: PolicyRule, context: dict[str, Any] | None) -> bool:
        """条件等值匹配：规则条件全部命中上下文才算匹配"""
        if not rule.conditions:
            return True
        if not context:
            return False
        return all(context.get(key) == value for key, value in rule.conditions.items())

    def evaluate(
        self,
        resource: str,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> PolicyEffect:
        """求值策略效果（deny 优先）

        Args:
            resource: 资源标识
            action: 操作标识
            context: 条件匹配上下文

        Returns:
            最终策略效果
        """
        matched = [
            rule
            for rule in self.list_rules()
            if self._match_pattern(rule.resource, resource)
            and self._match_pattern(rule.action, action)
            and self._match_conditions(rule, context)
        ]
        if not matched:
            return self._default_effect
        if any(rule.effect == PolicyEffect.DENY for rule in matched):
            logger.info("策略求值命中拒绝", resource=resource, action=action)
            return PolicyEffect.DENY
        return PolicyEffect.ALLOW
