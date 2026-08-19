"""输出过滤与 PII 脱敏模块

提供输出过滤器抽象基类、黑名单正则净化过滤器、中国手机号/身份证/
银行卡/邮箱 PII 脱敏过滤器，以及链式执行的过滤管道。
"""

import re
from abc import ABC, abstractmethod

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class FilterActionLog(BaseModel):
    """单条过滤动作日志"""

    filter_name: str = Field(description="过滤器名称")
    rule: str = Field(description="命中的规则名")
    count: int = Field(default=0, description="替换次数")


class FilterResult(BaseModel):
    """过滤结果：净化后文本 + 动作日志"""

    text: str = Field(description="净化后的文本")
    actions: list[FilterActionLog] = Field(default_factory=list, description="过滤动作日志")


class OutputFilter(ABC):
    """输出过滤器抽象基类"""

    @abstractmethod
    async def filter(self, text: str) -> FilterResult:
        """净化文本并返回动作日志"""
        ...


class RegexOutputFilter(OutputFilter):
    """黑名单正则净化过滤器"""

    def __init__(self, patterns: dict[str, str], replacement: str = "***"):
        self._compiled: dict[str, re.Pattern[str]] = {
            name: re.compile(pattern, re.IGNORECASE) for name, pattern in patterns.items()
        }
        self._replacement = replacement
        self._logger = logger.bind(component="RegexOutputFilter")

    async def filter(self, text: str) -> FilterResult:
        """将命中黑名单模式的内容替换为占位符"""
        actions: list[FilterActionLog] = []
        for name, pattern in self._compiled.items():
            text, count = pattern.subn(self._replacement, text)
            if count:
                actions.append(
                    FilterActionLog(filter_name="RegexOutputFilter", rule=name, count=count)
                )
                self._logger.info("黑名单模式净化", rule=name, count=count)
        return FilterResult(text=text, actions=actions)


class PIIFilter(OutputFilter):
    """PII 脱敏过滤器

    覆盖中国手机号（138****5678）、身份证、银行卡与邮箱。
    脱敏顺序：身份证 → 银行卡 → 手机号 → 邮箱，避免长号码被误匹配。
    """

    # (规则名, 正则, 替换模板)
    _PII_RULES: list[tuple[str, str, str]] = [
        ("id_card", r"(?<![0-9Xx])(\d{6})\d{8}(\d{3}[0-9Xx])(?![0-9Xx])", r"\1********\2"),
        ("bank_card", r"(?<!\d)(\d{4})\d{8,11}(\d{4})(?!\d)", r"\1********\2"),
        ("phone", r"(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)", r"\1****\2"),
        (
            "email",
            r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)",
            r"\1***\2",
        ),
    ]

    def __init__(self) -> None:
        self._compiled: list[tuple[str, re.Pattern[str], str]] = [
            (name, re.compile(pattern), repl) for name, pattern, repl in self._PII_RULES
        ]
        self._logger = logger.bind(component="PIIFilter")

    async def filter(self, text: str) -> FilterResult:
        """按序脱敏各类 PII 并记录动作日志"""
        actions: list[FilterActionLog] = []
        for name, pattern, repl in self._compiled:
            text, count = pattern.subn(repl, text)
            if count:
                actions.append(FilterActionLog(filter_name="PIIFilter", rule=name, count=count))
                self._logger.info("PII 脱敏", rule=name, count=count)
        return FilterResult(text=text, actions=actions)


class FilterPipeline:
    """过滤器链式执行管道"""

    def __init__(self, filters: list[OutputFilter] | None = None):
        self._filters: list[OutputFilter] = list(filters) if filters else []
        self._logger = logger.bind(component="FilterPipeline")

    def add_filter(self, output_filter: OutputFilter) -> None:
        """追加过滤器到管道末尾"""
        self._filters.append(output_filter)

    async def run(self, text: str) -> FilterResult:
        """依次执行所有过滤器，返回净化文本与合并的动作日志"""
        actions: list[FilterActionLog] = []
        for output_filter in self._filters:
            result = await output_filter.filter(text)
            text = result.text
            actions.extend(result.actions)
        return FilterResult(text=text, actions=actions)
