"""指标告警模块测试：规则评估、去重窗口、多渠道回调与 severity 分级"""

import asyncio

from agent_infra_capability.observability import (
    AlertComparison,
    AlertEvent,
    AlertManager,
    AlertRule,
    AlertSeverity,
)


def _rule(
    name: str = "llm_error_rate_high",
    metric: str = "llm_error_rate",
    threshold: float = 0.02,
    severity: AlertSeverity = AlertSeverity.CRITICAL,
    comparison: AlertComparison = AlertComparison.GT,
) -> AlertRule:
    """构造测试用告警规则"""
    return AlertRule(
        name=name,
        metric=metric,
        threshold=threshold,
        severity=severity,
        comparison=comparison,
    )


async def test_evaluate_triggers_when_threshold_breached():
    """指标越过阈值时应触发告警事件"""
    manager = AlertManager(rules=[_rule()])

    events = await manager.evaluate("llm_error_rate", 0.05)

    assert len(events) == 1
    event = events[0]
    assert event.rule_name == "llm_error_rate_high"
    assert event.metric == "llm_error_rate"
    assert event.value == 0.05
    assert event.threshold == 0.02
    assert event.severity is AlertSeverity.CRITICAL


async def test_evaluate_not_triggered_below_threshold():
    """指标未越过阈值或指标名不匹配时不应触发"""
    manager = AlertManager(rules=[_rule()])

    assert await manager.evaluate("llm_error_rate", 0.01) == []
    # 恰好等于阈值不触发（gt 为严格大于）
    assert await manager.evaluate("llm_error_rate", 0.02) == []
    # 指标名不匹配不触发
    assert await manager.evaluate("workflow_failure_rate", 0.99) == []


async def test_evaluate_lt_comparison():
    """lt 方向：指标低于阈值时告警（如可用率跌破下限）"""
    rule = _rule(
        name="availability_low",
        metric="availability",
        threshold=0.99,
        severity=AlertSeverity.WARNING,
        comparison=AlertComparison.LT,
    )
    manager = AlertManager(rules=[rule])

    assert await manager.evaluate("availability", 0.999) == []
    events = await manager.evaluate("availability", 0.95)
    assert len(events) == 1
    assert events[0].comparison is AlertComparison.LT


async def test_dedup_window_suppresses_repeat_alerts():
    """同规则在去重窗口内不重复告警，窗口过期后可再次触发"""
    manager = AlertManager(rules=[_rule()], dedup_window_seconds=0.2)

    first = await manager.evaluate("llm_error_rate", 0.05)
    assert len(first) == 1

    # 窗口内重复评估应被去重
    suppressed = await manager.evaluate("llm_error_rate", 0.08)
    assert suppressed == []

    # 窗口过期后再次触发
    await asyncio.sleep(0.25)
    again = await manager.evaluate("llm_error_rate", 0.06)
    assert len(again) == 1


async def test_reset_dedup_allows_immediate_retrigger():
    """清空去重记录后同规则可立即再次告警"""
    manager = AlertManager(rules=[_rule()], dedup_window_seconds=300.0)

    assert len(await manager.evaluate("llm_error_rate", 0.05)) == 1
    assert await manager.evaluate("llm_error_rate", 0.05) == []

    manager.reset_dedup()
    assert len(await manager.evaluate("llm_error_rate", 0.05)) == 1


async def test_multiple_channels_receive_alert():
    """告警事件应推送到全部注册渠道，单渠道异常不影响其他渠道"""
    manager = AlertManager(rules=[_rule()])
    received_a: list[AlertEvent] = []
    received_b: list[AlertEvent] = []

    async def channel_a(event: AlertEvent) -> None:
        received_a.append(event)

    async def broken_channel(event: AlertEvent) -> None:
        raise RuntimeError("渠道故障")

    async def channel_b(event: AlertEvent) -> None:
        received_b.append(event)

    manager.register_channel(channel_a)
    manager.register_channel(broken_channel)
    manager.register_channel(channel_b)

    events = await manager.evaluate("llm_error_rate", 0.05)

    assert len(events) == 1
    assert len(received_a) == 1
    assert len(received_b) == 1, "故障渠道不应阻断后续渠道推送"
    assert received_a[0].rule_name == "llm_error_rate_high"


async def test_severity_levels_per_rule():
    """同一指标可挂多条不同 severity 的规则，按各自阈值分级触发"""
    manager = AlertManager(
        rules=[
            _rule(name="p95_warning", metric="p95_latency", threshold=3.0,
                  severity=AlertSeverity.WARNING),
            _rule(name="p95_critical", metric="p95_latency", threshold=5.0,
                  severity=AlertSeverity.CRITICAL),
            _rule(name="p95_info", metric="p95_latency", threshold=1.0,
                  severity=AlertSeverity.INFO),
        ]
    )

    # 4s：越过 info/warning 阈值，未达 critical
    events = await manager.evaluate("p95_latency", 4.0)
    severities = {e.rule_name: e.severity for e in events}
    assert severities == {
        "p95_warning": AlertSeverity.WARNING,
        "p95_info": AlertSeverity.INFO,
    }

    # 6s：三条规则中仅 critical 未在去重窗口内，其余被去重
    events = await manager.evaluate("p95_latency", 6.0)
    assert [e.severity for e in events] == [AlertSeverity.CRITICAL]


async def test_add_rule_and_register_channel_after_init():
    """运行期追加规则与渠道后评估应即时生效"""
    manager = AlertManager()
    received: list[AlertEvent] = []

    async def channel(event: AlertEvent) -> None:
        received.append(event)

    assert await manager.evaluate("memory_usage", 0.95) == []

    manager.add_rule(
        _rule(name="memory_high", metric="memory_usage", threshold=0.8,
              severity=AlertSeverity.WARNING)
    )
    manager.register_channel(channel)

    events = await manager.evaluate("memory_usage", 0.95)
    assert len(events) == 1
    assert len(received) == 1
    assert len(manager.rules) == 1
