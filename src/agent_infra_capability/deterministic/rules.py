"""确定性规则引擎模块

提供结构化条件求值的业务规则引擎：算子限白名单枚举、deny 优先、
按 priority 排序短路求值、输出完整决策链供审计。严禁 eval。
"""

import re
from enum import Enum
from typing import Any

import structlog
from pydantic import BaseModel, Field, model_validator

logger = structlog.get_logger(__name__)

_MISSING = object()

# REGEX 算子的 ReDoS 防护参数（不引入第三方库，靠静态检查 + 输入截断兜底）
MAX_REGEX_PATTERN_LENGTH = 256
MAX_REGEX_INPUT_LENGTH = 10000

# 转义序列在静态检查前先剔除，避免 \+ \* 等字面量造成误判
_ESCAPE_SEQUENCE = re.compile(r"\\.")
_QUANTIFIER = r"(?:[*+]|\{\d+(?:,\d*)?\})"
# 启发式一：被量词修饰的分组内部又含量词，如 (x+)+ / (x*)* / (x+)* / (.*){10}
_NESTED_QUANTIFIER = re.compile(rf"\((?:[^()]*{_QUANTIFIER})[^()]*\)\s*{_QUANTIFIER}")
# 启发式二：被量词修饰的分组直接嵌套在另一个被量词修饰的分组内，如 ((x)*)*
_NESTED_QUANTIFIED_GROUP = re.compile(rf"\)\s*{_QUANTIFIER}\s*\)\s*{_QUANTIFIER}")


def _validate_regex_pattern(pattern: str) -> None:
    """对 REGEX 算子的正则做静态安全检查（长度上限 + 灾难性回溯启发式 + 可编译）

    Raises:
        ValueError: 正则超长、存在嵌套量词回溯风险或语法非法时抛出，
            由 Pydantic 包装为 ValidationError，使非法规则在构造阶段即失败。
    """
    if len(pattern) > MAX_REGEX_PATTERN_LENGTH:
        raise ValueError(
            f"REGEX 算子的正则长度 {len(pattern)} 超过上限 "
            f"{MAX_REGEX_PATTERN_LENGTH}，存在正则回溯攻击（ReDoS）风险"
        )
    stripped = _ESCAPE_SEQUENCE.sub("", pattern)
    if _NESTED_QUANTIFIER.search(stripped) or _NESTED_QUANTIFIED_GROUP.search(stripped):
        raise ValueError(
            f"REGEX 算子的正则存在嵌套量词（如 (x+)+ / (x*)* / (.*){{n}}），"
            f"可能引发灾难性回溯（ReDoS），已拒绝: {pattern!r}"
        )
    try:
        re.compile(pattern)
    except re.error as e:
        raise ValueError(f"REGEX 算子的正则语法非法: {pattern!r}（{e}）") from e


class RuleOperator(str, Enum):
    """规则算子白名单枚举"""

    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GE = "ge"
    LT = "lt"
    LE = "le"
    IN = "in"
    NOT_IN = "not_in"
    REGEX = "regex"


class RuleEffect(str, Enum):
    """规则命中后的处置效果"""

    ALLOW = "allow"
    DENY = "deny"
    QUEUE = "queue"
    REVIEW = "review"


def _resolve_field(data: dict[str, Any], field_path: str) -> Any:
    """按点号路径从嵌套字典中取值，缺失时返回哨兵对象"""
    current: Any = data
    for part in field_path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return _MISSING
    return current


class RuleCondition(BaseModel):
    """规则条件模型（结构化求值，严禁 eval）"""

    field: str = Field(description="待校验字段名（支持点号嵌套路径）")
    operator: RuleOperator = Field(description="比较算子（白名单枚举）")
    value: Any = Field(default=None, description="比较目标值")

    @model_validator(mode="after")
    def _check_regex_value(self) -> "RuleCondition":
        """REGEX 算子的正则在构造阶段即做 ReDoS 静态检查，非法直接拒绝"""
        if self.operator is RuleOperator.REGEX:
            _validate_regex_pattern(str(self.value))
        return self

    def evaluate(self, data: dict[str, Any]) -> bool:
        """对输入数据进行结构化条件求值

        字段缺失或类型不可比较时一律返回 False（安全默认）。
        """
        actual = _resolve_field(data, self.field)
        if actual is _MISSING:
            return False
        try:
            if self.operator is RuleOperator.EQ:
                return bool(actual == self.value)
            if self.operator is RuleOperator.NE:
                return bool(actual != self.value)
            if self.operator is RuleOperator.GT:
                return bool(actual > self.value)
            if self.operator is RuleOperator.GE:
                return bool(actual >= self.value)
            if self.operator is RuleOperator.LT:
                return bool(actual < self.value)
            if self.operator is RuleOperator.LE:
                return bool(actual <= self.value)
            if self.operator is RuleOperator.IN:
                return actual in self.value
            if self.operator is RuleOperator.NOT_IN:
                return actual not in self.value
            if self.operator is RuleOperator.REGEX:
                return re.search(str(self.value), self._bounded_text(actual)) is not None
        except (TypeError, re.error) as e:
            logger.warning(
                "规则条件求值失败，按不匹配处理",
                field=self.field,
                operator=self.operator.value,
                error=str(e),
            )
            return False
        return False

    def _bounded_text(self, actual: Any) -> str:
        """限制参与正则匹配的文本长度，避免超长输入放大回溯开销"""
        text = str(actual)
        if len(text) > MAX_REGEX_INPUT_LENGTH:
            logger.warning(
                "待匹配文本超过长度上限，已截断后求值",
                field=self.field,
                text_length=len(text),
                max_length=MAX_REGEX_INPUT_LENGTH,
            )
            return text[:MAX_REGEX_INPUT_LENGTH]
        return text


class BusinessRule(BaseModel):
    """业务规则模型"""

    name: str = Field(description="规则名称（唯一标识）")
    conditions: list[RuleCondition] = Field(description="条件列表（全部满足才命中）")
    effect: RuleEffect = Field(description="命中后的处置效果")
    priority: int = Field(default=0, description="优先级（数值越大越先求值）")
    reason: str = Field(default="", description="规则触发原因说明（供审计）")

    def matches(self, data: dict[str, Any]) -> bool:
        """判断规则是否命中（所有条件均满足）"""
        return all(condition.evaluate(data) for condition in self.conditions)


class RuleDecision(BaseModel):
    """规则引擎决策结果"""

    effect: RuleEffect = Field(description="最终处置效果")
    matched_rules: list[str] = Field(default_factory=list, description="命中的规则名列表")
    decision_chain: list[dict[str, Any]] = Field(
        default_factory=list, description="决策链（求值了哪些规则、是否命中、为何拦截）"
    )
    reason: str = Field(default="", description="最终决策原因")


class RuleEngine:
    """确定性规则引擎

    求值策略：deny 规则优先求值，其余规则按 priority 降序短路求值；
    无规则命中时默认放行。全程记录决策链供审计。
    """

    def __init__(self, rules: list[BusinessRule] | None = None):
        self._rules: list[BusinessRule] = list(rules) if rules else []
        self._logger = logger.bind(component="RuleEngine")

    def add_rule(self, rule: BusinessRule) -> None:
        """添加业务规则"""
        self._rules.append(rule)

    @property
    def rules(self) -> list[BusinessRule]:
        """当前已注册的规则列表"""
        return list(self._rules)

    def evaluate(self, data: dict[str, Any]) -> RuleDecision:
        """对输入数据求值，返回决策结果（deny 优先、priority 短路）"""
        chain: list[dict[str, Any]] = []
        deny_rules = sorted(
            (r for r in self._rules if r.effect is RuleEffect.DENY),
            key=lambda r: r.priority,
            reverse=True,
        )
        other_rules = sorted(
            (r for r in self._rules if r.effect is not RuleEffect.DENY),
            key=lambda r: r.priority,
            reverse=True,
        )
        for rule in deny_rules + other_rules:
            matched = rule.matches(data)
            chain.append(
                {
                    "rule": rule.name,
                    "effect": rule.effect.value,
                    "priority": rule.priority,
                    "matched": matched,
                    "reason": rule.reason if matched else "",
                }
            )
            if matched:
                self._logger.info(
                    "规则命中，短路返回",
                    rule=rule.name,
                    effect=rule.effect.value,
                    reason=rule.reason,
                )
                return RuleDecision(
                    effect=rule.effect,
                    matched_rules=[rule.name],
                    decision_chain=chain,
                    reason=rule.reason or f"规则 {rule.name} 命中",
                )
        return RuleDecision(
            effect=RuleEffect.ALLOW,
            matched_rules=[],
            decision_chain=chain,
            reason="无规则命中，默认放行",
        )
