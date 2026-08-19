import asyncio

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.models import AgentResult, AgentType, TaskDefinition
from agent_infra_agent.registry import AgentRegistry
from agent_infra_agent.sub_agents.code_agent import CodeAgent
from agent_infra_agent.sub_agents.data import DataAgent
from agent_infra_agent.sub_agents.hermes_agent import HermesAgent
from agent_infra_agent.sub_agents.ops import OpsAgent
from agent_infra_agent.sub_agents.research import ResearchAgent

logger = structlog.get_logger(__name__)


class SubAgentDispatcher:
    """子 Agent 调度器，根据任务类型路由到合适的子 Agent"""

    def __init__(self, settings: AgentSettings | None = None, evolution_engine=None):
        self._settings = settings or AgentSettings()
        self._evolution_engine = evolution_engine
        self._registry = AgentRegistry(
            settings=self._settings, evolution_engine=self._evolution_engine
        )
        # 委派递归深度上限（防止 HERMES 子代理链式委派自身造成无限递归 / 资源爆炸）
        # 从 AgentSettings.MAX_DISPATCH_DEPTH 读取，支持配置化（O14）
        self._max_dispatch_depth = max(1, self._settings.MAX_DISPATCH_DEPTH)
        self._setup_default_agents()
        self._logger = logger.bind(component="SubAgentDispatcher")

    def _setup_default_agents(self) -> None:
        """注册默认的子 Agent 类型"""
        self._registry.register(ResearchAgent, AgentType.RESEARCH)
        self._registry.register(CodeAgent, AgentType.CODE)
        self._registry.register(OpsAgent, AgentType.OPS)
        self._registry.register(DataAgent, AgentType.DATA)
        self._registry.register(HermesAgent, AgentType.HERMES)

    async def dispatch(
        self, task: TaskDefinition, depth: int = 0
    ) -> AgentResult:
        """将任务路由到合适的子 Agent 执行

        depth: 当前委派深度。超过配置的上限（self._max_dispatch_depth）时拒绝执行，
        防止 HERMES 子代理链式委派自身造成无限递归 / 资源爆炸。
        """
        if depth > self._max_dispatch_depth:
            self._logger.error(
                "委派深度超限，拒绝执行",
                task_id=task.task_id,
                depth=depth,
                max_depth=self._max_dispatch_depth,
            )
            return AgentResult(
                agent_id="dispatcher",
                task_id=task.task_id,
                status="failed",
                error=f"委派深度超过上限（{self._max_dispatch_depth}），拒绝递归委派",
            )
        agent = self._select_agent(task.task_type)
        if agent is None:
            self._logger.error("无法找到匹配的 Agent", task_type=task.task_type.value)
            return AgentResult(
                agent_id="dispatcher",
                task_id=task.task_id,
                status="failed",
                error=f"未注册的 Agent 类型: {task.task_type.value}",
            )
        self._logger.info(
            "调度任务到 Agent",
            task_id=task.task_id,
            agent_type=task.task_type.value,
            agent_id=agent.agent_id,
        )
        if not agent._initialized:
            await agent.initialize()
        try:
            result = await agent.execute(task)
            return result
        except Exception as e:
            self._logger.error("Agent 执行失败", agent_id=agent.agent_id, error=str(e))
            return AgentResult(
                agent_id=agent.agent_id,
                task_id=task.task_id,
                status="failed",
                error=str(e),
            )

    async def dispatch_parallel(self, tasks: list[TaskDefinition]) -> list[AgentResult]:
        """并行调度多个任务"""
        self._logger.info("并行调度任务", count=len(tasks))
        results = await asyncio.gather(
            *[self.dispatch(task) for task in tasks],
            return_exceptions=True,
        )
        processed_results = []
        for r in results:
            if isinstance(r, Exception):
                processed_results.append(AgentResult(
                    agent_id="dispatcher",
                    task_id="unknown",
                    status="failed",
                    error=str(r),
                ))
            else:
                processed_results.append(r)
        return processed_results

    def _select_agent(self, task_type: AgentType) -> BaseAgent | None:
        """根据任务类型选择 Agent"""
        return self._registry.get(task_type)
