from typing import Any

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.models import AgentType, TaskDefinition

logger = structlog.get_logger(__name__)


class ResearchAgent(BaseAgent):
    """研究 Agent，负责信息检索、分析和综合报告生成"""

    def __init__(self, config=None, settings=None, evolution_engine=None):
        if config is None:
            from agent_infra_agent.models import AgentConfig
            config = AgentConfig(agent_type=AgentType.RESEARCH, name="ResearchAgent")
        super().__init__(config=config, settings=settings)
        self._evolution_engine = evolution_engine

    @property
    def agent_type(self) -> AgentType:
        return AgentType.RESEARCH

    async def _process(self, task: TaskDefinition) -> Any:
        """模拟研究流程：信息检索 -> 分析 -> 综合 -> 报告生成"""
        description = task.description
        input_data = task.input_data or {}

        # 技能提醒：查询相关技能
        relevant_skills = []
        if self._evolution_engine:
            relevant_skills = await self._evolution_engine.get_relevant_skills(description)

        # 模拟信息检索
        search_results = [
            {"source": "知识库", "relevance": 0.95, "content": f"关于 '{description}' 的相关知识"},
            {
                "source": "外部搜索",
                "relevance": 0.85,
                "content": f"关于 '{description}' 的外部信息",
            },
        ]

        # 模拟分析
        analysis = {
            "key_findings": [f"发现1: 与 '{description}' 相关的核心要点"],
            "data_points": input_data.get("data_points", 3),
            "confidence": 0.88,
        }

        # 模拟报告生成
        report = {
            "task_id": task.task_id,
            "topic": description,
            "search_results": search_results,
            "analysis": analysis,
            "summary": f"研究完成：关于 '{description}' 的综合分析报告",
            "recommendations": [f"建议1: 针对 '{description}' 的行动建议"],
        }

        # 添加技能信息到结果
        report["relevant_skills"] = [s.get("skill_id", "") for s in relevant_skills]

        # 触发进化引擎学习
        if self._evolution_engine:
            await self._evolution_engine.on_task_complete(
                agent_id=self.agent_id,
                task={
                    "task_id": task.task_id,
                    "description": description,
                    "type": task.task_type.value,
                },
                result={"status": "completed", "output": str(report)[:200]},
                feedback=input_data.get("feedback"),
            )

        self._logger.info("研究任务完成", task_id=task.task_id, topic=description)
        return report

    def write_todos(self, task_description: str) -> list:
        """DeepAgents 风格的任务分解工具"""
        from agent_infra_agent.models import TodoItem, TodoStatus
        steps = ["收集资料", "分析核心问题", "综合研究发现", "撰写研究报告"]
        return [
            TodoItem(content=f"{step}：{task_description}", status=TodoStatus.PENDING)
            for step in steps
        ]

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
