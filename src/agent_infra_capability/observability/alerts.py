"""指标告警模块

提供告警规则（AlertRule）与告警管理器（AlertManager）：按规则评估指标、
同规则去重窗口内不重复告警、告警事件推送到注册的回调渠道（邮件/IM 等
由使用方注入）。纯内存实现，无外部依赖。
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from enum import Enum

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class AlertSeverity(str, Enum):
    """告警严重级别"""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertComparison(str, Enum):
    """告警比较方向"""

    GT = "gt"
    LT = "lt"


class AlertRule(BaseModel):
    """告警规则"""

    name: str = Field(description="规则名称（唯一标识，去重按规则名）")
    metric: str = Field(description="监控的指标名")
    threshold: float = Field(description="告警阈值")
    window_seconds: float = Field(default=300.0, description="指标观察窗口（秒）")
    severity: AlertSeverity = Field(
        default=AlertSeverity.WARNING, description="告警严重级别（info/warning/critical）"
    )
    comparison: AlertComparison = Field(
        default=AlertComparison.GT, description="比较方向：gt=超过阈值告警，lt=低于阈值告警"
    )

    def is_breached(self, value: float) -> bool:
        """判断指标值是否越过阈值"""
        if self.comparison is AlertComparison.GT:
            return value > self.threshold
        return value < self.threshold


class AlertEvent(BaseModel):
    """告警事件（推送给各渠道回调）"""

    rule_name: str = Field(description="触发的规则名")
    metric: str = Field(description="指标名")
    value: float = Field(description="触发时的指标值")
    threshold: float = Field(description="规则阈值")
    severity: AlertSeverity = Field(description="告警严重级别")
    comparison: AlertComparison = Field(description="比较方向")
    triggered_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="触发时间（UTC）"
    )


AlertChannel = Callable[[AlertEvent], Awaitable[None]]
"""告警渠道回调类型：接收告警事件的异步回调（渠道实现由使用方注入）"""


class AlertManager:
    """告警管理器

    按规则评估指标值，触发时推送告警事件到全部注册渠道；同一规则在
    去重窗口（默认 5 分钟，可配）内不重复告警。纯内存实现。
    """

    def __init__(
        self,
        rules: list[AlertRule] | None = None,
        dedup_window_seconds: float = 300.0,
    ) -> None:
        self._rules: list[AlertRule] = list(rules) if rules else []
        self._dedup_window_seconds = dedup_window_seconds
        self._channels: list[AlertChannel] = []
        # 规则名 -> 最近一次触发的单调时钟时间戳（用于去重窗口判断）
        self._last_fired: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self._logger = logger.bind(component="AlertManager")

    def add_rule(self, rule: AlertRule) -> None:
        """添加告警规则"""
        self._rules.append(rule)

    @property
    def rules(self) -> list[AlertRule]:
        """当前已注册的规则列表"""
        return list(self._rules)

    def register_channel(self, callback: AlertChannel) -> None:
        """注册告警渠道回调（邮件/IM/Webhook 等由使用方实现）"""
        self._channels.append(callback)

    async def evaluate(self, metric_name: str, value: float) -> list[AlertEvent]:
        """按规则评估指标值，返回本次实际触发（未被去重）的告警事件列表"""
        events: list[AlertEvent] = []
        async with self._lock:
            now = time.monotonic()
            for rule in self._rules:
                if rule.metric != metric_name or not rule.is_breached(value):
                    continue
                last = self._last_fired.get(rule.name)
                if last is not None and now - last < self._dedup_window_seconds:
                    self._logger.debug(
                        "告警在去重窗口内，跳过重复触发",
                        rule=rule.name,
                        metric=metric_name,
                        value=value,
                    )
                    continue
                self._last_fired[rule.name] = now
                events.append(
                    AlertEvent(
                        rule_name=rule.name,
                        metric=rule.metric,
                        value=value,
                        threshold=rule.threshold,
                        severity=rule.severity,
                        comparison=rule.comparison,
                    )
                )

        for event in events:
            self._logger.warning(
                "告警触发",
                rule=event.rule_name,
                metric=event.metric,
                value=event.value,
                threshold=event.threshold,
                severity=event.severity.value,
            )
            await self._notify(event)
        return events

    async def _notify(self, event: AlertEvent) -> None:
        """推送告警事件到全部注册渠道，单渠道失败不影响其他渠道"""
        for channel in self._channels:
            try:
                await channel(event)
            except Exception as exc:
                self._logger.error(
                    "告警渠道推送失败", rule=event.rule_name, error=str(exc)
                )

    def reset_dedup(self) -> None:
        """清空去重记录（测试或窗口轮换用）"""
        self._last_fired.clear()
