from typing import Any

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.evolution.engine import EvolutionEngine
from agent_infra_agent.models import AgentType, TaskDefinition

logger = structlog.get_logger(__name__)


class CodeAgent(BaseAgent):
    """代码 Agent，负责代码生成、审查和调试，集成 Builder+Critic 模式"""

    def __init__(self, config=None, settings=None, evolution_engine=None):
        if config is None:
            from agent_infra_agent.models import AgentConfig
            config = AgentConfig(agent_type=AgentType.CODE, name="CodeAgent")
        super().__init__(config=config, settings=settings)
        self._evolution_engine = evolution_engine

    @property
    def agent_type(self) -> AgentType:
        return AgentType.CODE

    async def _process(self, task: TaskDefinition) -> Any:
        """模拟代码生成流程：需求分析 -> 代码生成 -> 审查 -> 调试"""
        description = task.description
        input_data = task.input_data or {}

        # 技能提醒：查询相关技能
        relevant_skills = []
        if self._evolution_engine:
            relevant_skills = await self._evolution_engine.get_relevant_skills(description)

        # 模拟需求分析
        requirements = {
            "language": input_data.get("language", "python"),
            "framework": input_data.get("framework", "通用"),
            "features": input_data.get("features", [description]),
        }

        # 模拟代码生成（Builder 阶段）
        generated_code = f"# 自动生成的代码\n# 任务: {description}\ndef solution():\n    pass\n"

        # 模拟代码审查（Critic 阶段）
        review = {
            "quality_score": 0.85,
            "issues": [],
            "suggestions": ["建议添加类型注解", "建议增加错误处理"],
            "approved": True,
        }

        # 模拟调试
        debug_result = {
            "tests_passed": True,
            "bugs_found": 0,
            "performance": "良好",
        }

        result = {
            "task_id": task.task_id,
            "requirements": requirements,
            "generated_code": generated_code,
            "review": review,
            "debug_result": debug_result,
            "summary": f"代码生成完成：'{description}'",
        }

        # 添加技能信息到结果
        result["relevant_skills"] = [s.get("skill_id", "") for s in relevant_skills]

        # 触发进化引擎学习
        if self._evolution_engine:
            await self._evolution_engine.on_task_complete(
                agent_id=self.agent_id,
                task={"task_id": task.task_id, "description": description, "type": task.task_type.value},
                result={"status": "completed", "output": str(result)[:200]},
                feedback=input_data.get("feedback"),
            )

        self._logger.info("代码任务完成", task_id=task.task_id, description=description)
        return result

    def write_todos(self, task_description: str) -> list:
        """DeepAgents 风格的任务分解工具"""
        from agent_infra_agent.models import TodoItem, TodoStatus
        steps = ["需求分析", "编写测试", "编码实现", "代码审查", "修复问题"]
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
