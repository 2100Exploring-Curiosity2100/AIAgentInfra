from typing import Any, Dict, List, Optional, Type

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.models import AgentConfig, AgentType

logger = structlog.get_logger(__name__)


class AgentRegistry:
    """Agent 注册表，管理 Agent 类型的注册、查找和实例化"""

    def __init__(self, settings: Optional[AgentSettings] = None, evolution_engine=None):
        self._registry: Dict[AgentType, Type[BaseAgent]] = {}
        self._instances: Dict[AgentType, BaseAgent] = {}
        self._settings = settings or AgentSettings()
        self._evolution_engine = evolution_engine
        self._logger = logger

    def register(self, agent_class: Type[BaseAgent], agent_type: Optional[AgentType] = None) -> None:
        """注册 Agent 类到注册表"""
        atype = agent_type or agent_class.agent_type
        if atype in self._registry:
            self._logger.warning("Agent 类型已注册，将被覆盖", agent_type=atype.value)
        self._registry[atype] = agent_class
        self._logger.info("注册 Agent 类型", agent_type=atype.value, agent_class=agent_class.__name__)

    def get(self, agent_type: AgentType) -> Optional[BaseAgent]:
        """获取指定类型的 Agent 实例（单例模式）"""
        if agent_type not in self._registry:
            self._logger.warning("未注册的 Agent 类型", agent_type=agent_type.value)
            return None
        if agent_type not in self._instances:
            self._instances[agent_type] = self.create_agent(agent_type)
        return self._instances[agent_type]

    def list(self) -> List[AgentType]:
        """列出所有已注册的 Agent 类型"""
        return list(self._registry.keys())

    def create_agent(self, agent_type: AgentType, config: Optional[AgentConfig] = None) -> BaseAgent:
        """工厂方法：创建指定类型的 Agent 实例"""
        if agent_type not in self._registry:
            raise ValueError(f"未注册的 Agent 类型: {agent_type.value}")
        agent_class = self._registry[agent_type]
        agent_config = config or AgentConfig(agent_type=agent_type)
        kwargs: Dict[str, Any] = {"config": agent_config, "settings": self._settings}
        if self._evolution_engine is not None:
            kwargs["evolution_engine"] = self._evolution_engine
        try:
            instance = agent_class(**kwargs)
        except TypeError:
            instance = agent_class(config=agent_config, settings=self._settings)
        self._logger.info(
            "创建 Agent 实例",
            agent_type=agent_type.value,
            agent_id=agent_config.agent_id,
        )
        return instance
