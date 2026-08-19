from collections.abc import Callable
from enum import Enum
from typing import Any

from ..models import ChannelType, Message, User
from .router import BaseRouter, RoutingDecision


class RuleType(str, Enum):
    CHANNEL = "channel"
    USER = "user"
    CONTENT = "content"


class RoutingRule:
    def __init__(
        self,
        rule_type: RuleType,
        condition: str | Callable[[Any], bool],
        agent_id: str,
        priority: int = 0
    ):
        self.rule_type = rule_type
        self.condition = condition
        self.agent_id = agent_id
        self.priority = priority

    def matches(
        self,
        message: Message,
        user: User,
        channel_type: ChannelType,
        channel_id: str | None = None
    ) -> bool:
        if self.rule_type == RuleType.CHANNEL:
            if isinstance(self.condition, str):
                return channel_type.value == self.condition
            return bool(self.condition(channel_type))
        elif self.rule_type == RuleType.USER:
            if isinstance(self.condition, str):
                return user.id == self.condition
            return bool(self.condition(user))
        elif self.rule_type == RuleType.CONTENT:
            if isinstance(self.condition, str):
                return self.condition.lower() in message.content.lower()
            return bool(self.condition(message.content))
        return False


class RuleBasedRouter(BaseRouter):
    def __init__(self, default_agent_id: str = "default_agent"):
        self.rules: list[RoutingRule] = []
        self.default_agent_id = default_agent_id
        self._setup_default_rules()

    def _setup_default_rules(self) -> None:
        """设置默认路由规则"""
        self.add_rule(RoutingRule(
            rule_type=RuleType.CONTENT,
            condition="研究",
            agent_id="research_agent",
            priority=10,
        ))
        self.add_rule(RoutingRule(
            rule_type=RuleType.CONTENT,
            condition="代码",
            agent_id="code_agent",
            priority=10,
        ))
        self.add_rule(RoutingRule(
            rule_type=RuleType.CONTENT,
            condition="运维",
            agent_id="ops_agent",
            priority=10,
        ))
        self.add_rule(RoutingRule(
            rule_type=RuleType.CONTENT,
            condition="数据",
            agent_id="data_agent",
            priority=10,
        ))
        self.add_rule(RoutingRule(
            rule_type=RuleType.CHANNEL,
            condition="slack",
            agent_id="research_agent",
            priority=5,
        ))
        self.add_rule(RoutingRule(
            rule_type=RuleType.CHANNEL,
            condition="discord",
            agent_id="research_agent",
            priority=5,
        ))

    def add_rule(self, rule: RoutingRule) -> None:
        self.rules.append(rule)
        self.rules.sort(key=lambda r: -r.priority)

    async def route(
        self,
        message: Message,
        user: User,
        channel_type: ChannelType,
        channel_id: str | None = None
    ) -> RoutingDecision:
        for rule in self.rules:
            if rule.matches(message, user, channel_type, channel_id):
                return RoutingDecision(
                    agent_id=rule.agent_id,
                    metadata={"matched_rule": rule.rule_type}
                )
        return RoutingDecision(agent_id=self.default_agent_id)
