from typing import Any

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.evolution.engine import EvolutionEngine
from agent_infra_agent.models import AgentType, TaskDefinition

logger = structlog.get_logger(__name__)


class DataAgent(BaseAgent):
    """数据 Agent，负责数据查询、分析、可视化和报告生成"""

    def __init__(self, config=None, settings=None, evolution_engine=None):
        if config is None:
            from agent_infra_agent.models import AgentConfig
            config = AgentConfig(agent_type=AgentType.DATA, name="DataAgent")
        super().__init__(config=config, settings=settings)
        self._evolution_engine = evolution_engine

    @property
    def agent_type(self) -> AgentType:
        return AgentType.DATA

    async def _process(self, task: TaskDefinition) -> Any:
        """模拟数据处理流程：数据查询 -> 分析 -> 可视化 -> 报告生成"""
        description = task.description
        input_data = task.input_data or {}

        # 技能提醒：查询相关技能
        relevant_skills = []
        if self._evolution_engine:
            relevant_skills = await self._evolution_engine.get_relevant_skills(description)

        # 模拟数据查询
        query_result = {
            "rows_affected": input_data.get("rows", 100),
            "columns": input_data.get("columns", ["id", "name", "value"]),
            "sample_data": [{"id": 1, "name": "示例", "value": 42}],
        }

        # 模拟数据分析
        analysis = {
            "statistics": {
                "mean": 42.5,
                "median": 40.0,
                "std_dev": 12.3,
            },
            "trends": [f"趋势1: 与 '{description}' 相关的数据趋势"],
            "anomalies": [],
        }

        # 模拟可视化
        visualization = {
            "chart_type": input_data.get("chart_type", "bar"),
            "data_points": 100,
            "description": f"'{description}' 的数据可视化",
        }

        # 模拟报告生成
        report = {
            "task_id": task.task_id,
            "query_result": query_result,
            "analysis": analysis,
            "visualization": visualization,
            "summary": f"数据分析完成：关于 '{description}' 的数据报告",
            "insights": [f"洞察1: 基于 '{description}' 的数据分析洞察"],
        }

        # 添加技能信息到结果
        report["relevant_skills"] = [s.get("skill_id", "") for s in relevant_skills]

        # 触发进化引擎学习
        if self._evolution_engine:
            await self._evolution_engine.on_task_complete(
                agent_id=self.agent_id,
                task={"task_id": task.task_id, "description": description, "type": task.task_type.value},
                result={"status": "completed", "output": str(report)[:200]},
                feedback=input_data.get("feedback"),
            )

        self._logger.info("数据任务完成", task_id=task.task_id, description=description)
        return report

    def write_todos(self, task_description: str) -> list:
        """DeepAgents 风格的任务分解工具"""
        from agent_infra_agent.models import TodoItem, TodoStatus
        steps = ["数据收集", "数据清洗", "数据分析", "结果可视化", "报告生成"]
        return [TodoItem(content=f"{step}：{task_description}", status=TodoStatus.PENDING) for step in steps]

    async def delegate_task(self, task_type, description: str, input_data=None) -> Any:
        """子代理委派工具：将子任务委派给其他专业代理"""
        if not hasattr(self, '_dispatcher') or self._dispatcher is None:
            from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher
            self._dispatcher = SubAgentDispatcher(settings=self._settings)

        from agent_infra_agent.models import TaskDefinition
        sub_task = TaskDefinition(
            task_id=f"delegated_{hash(description) % 10000}",
            task_type=task_type,
            description=description,
            input_data=input_data or {},
        )
        return await self._dispatcher.dispatch(sub_task)
