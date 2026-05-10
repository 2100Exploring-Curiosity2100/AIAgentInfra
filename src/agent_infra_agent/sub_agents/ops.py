from typing import Any

import structlog

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.config import AgentSettings
from agent_infra_agent.evolution.engine import EvolutionEngine
from agent_infra_agent.models import AgentType, TaskDefinition

logger = structlog.get_logger(__name__)


class OpsAgent(BaseAgent):
    """运维 Agent，负责监控、告警处理、故障排查和自动修复"""

    def __init__(self, config=None, settings=None, evolution_engine=None):
        if config is None:
            from agent_infra_agent.models import AgentConfig
            config = AgentConfig(agent_type=AgentType.OPS, name="OpsAgent")
        super().__init__(config=config, settings=settings)
        self._evolution_engine = evolution_engine

    @property
    def agent_type(self) -> AgentType:
        return AgentType.OPS

    async def _process(self, task: TaskDefinition) -> Any:
        """模拟运维流程：监控检查 -> 告警处理 -> 故障排查 -> 自动修复"""
        description = task.description
        input_data = task.input_data or {}

        # 技能提醒：查询相关技能
        relevant_skills = []
        if self._evolution_engine:
            relevant_skills = await self._evolution_engine.get_relevant_skills(description)

        # 模拟监控检查
        monitoring = {
            "status": "healthy",
            "metrics": {
                "cpu_usage": input_data.get("cpu_usage", "45%"),
                "memory_usage": input_data.get("memory_usage", "62%"),
                "error_rate": input_data.get("error_rate", "0.5%"),
            },
            "alerts": [],
        }

        # 模拟告警处理
        alert_handling = {
            "active_alerts": 0,
            "resolved_alerts": 0,
            "escalated": False,
        }

        # 模拟故障排查
        troubleshooting = {
            "diagnosis": f"针对 '{description}' 的故障诊断结果",
            "root_cause": "未发现明显故障",
            "severity": "low",
        }

        # 模拟自动修复
        remediation = {
            "actions_taken": ["执行健康检查", "验证服务状态"],
            "auto_fixed": False,
            "requires_manual": False,
        }

        result = {
            "task_id": task.task_id,
            "monitoring": monitoring,
            "alert_handling": alert_handling,
            "troubleshooting": troubleshooting,
            "remediation": remediation,
            "summary": f"运维任务完成：'{description}'",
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

        self._logger.info("运维任务完成", task_id=task.task_id, description=description)
        return result

    def write_todos(self, task_description: str) -> list:
        """DeepAgents 风格的任务分解工具"""
        from agent_infra_agent.models import TodoItem, TodoStatus
        steps = ["环境检查", "问题定位", "制定修复方案", "执行修复", "验证结果"]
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
