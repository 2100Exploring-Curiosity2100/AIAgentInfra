from typing import Any, Dict, Optional
import hashlib

import structlog

from agent_infra_access.models import Message, MessageRole
from agent_infra_access.routing.engine import DownstreamService

from .workflows.simple_linear import create_simple_linear_workflow

try:
    from agent_infra_agent.models import AgentType, TaskDefinition
    from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher
    from agent_infra_agent.pbc.workflow import PBCWorkflow
    _AGENT_LAYER_AVAILABLE = True
except ImportError:
    _AGENT_LAYER_AVAILABLE = False

logger = structlog.get_logger(__name__)


class OrchestrationService(DownstreamService):
    def __init__(self, use_agent_layer: bool = True):
        self._use_agent_layer = use_agent_layer
        self._workflow = create_simple_linear_workflow().compile()
        self._dispatcher: Optional["SubAgentDispatcher"] = None
        self._pbc_workflow: Optional["PBCWorkflow"] = None
        if use_agent_layer and _AGENT_LAYER_AVAILABLE:
            try:
                self._dispatcher = SubAgentDispatcher()
                self._pbc_workflow = PBCWorkflow()
                logger.info("Agent 层集成已启用")
            except Exception as e:
                logger.warning("Agent 层初始化失败，回退到简单工作流", error=str(e))
                self._use_agent_layer = False

    def _determine_agent_type(self, agent_id: str, message: Message) -> "AgentType":
        """根据 agent_id 和消息内容确定任务类型"""
        if not self._use_agent_layer:
            from agent_infra_agent.models import AgentType
            return AgentType.GENERAL

        agent_id_lower = agent_id.lower()
        content_lower = message.content.lower()
        if "research" in agent_id_lower or "研究" in content_lower:
            return AgentType.RESEARCH
        elif "code" in agent_id_lower or "代码" in content_lower or "编程" in content_lower:
            return AgentType.CODE
        elif "ops" in agent_id_lower or "运维" in content_lower or "监控" in content_lower:
            return AgentType.OPS
        elif "data" in agent_id_lower or "数据" in content_lower or "分析" in content_lower:
            return AgentType.DATA
        return AgentType.GENERAL

    def _should_use_pbc(self, agent_id: str, message: Message) -> bool:
        """判断是否应使用 PBC 工作流"""
        content_lower = message.content.lower()
        pbc_keywords = ["开发", "写代码", "实现功能", "develop", "implement", "code", "build"]
        return any(kw in content_lower for kw in pbc_keywords)

    async def process_message(
        self,
        message: Message,
        agent_id: str,
        metadata: Dict[str, Any]
    ) -> Message:
        if self._use_agent_layer and self._dispatcher is not None:
            return await self._process_with_agent_layer(message, agent_id, metadata)
        else:
            return await self._process_with_workflow(message, agent_id, metadata)

    async def _process_with_agent_layer(
        self,
        message: Message,
        agent_id: str,
        metadata: Dict[str, Any]
    ) -> Message:
        """通过 Agent 层处理消息"""
        if self._should_use_pbc(agent_id, message) and self._pbc_workflow is not None:
            try:
                plan = await self._pbc_workflow.execute(message.content)
                response_content = f"PBC 工作流执行完成。计划ID: {plan.plan_id}，状态: {plan.status}\n"
                for task in plan.subtasks:
                    response_content += f"  - {task.description}: {task.status.value}\n"
                return Message(
                    session_id=message.session_id,
                    role=MessageRole.ASSISTANT,
                    content=response_content,
                    metadata={
                        "agent_id": agent_id,
                        "plan_id": plan.plan_id,
                        "pbc_mode": True,
                        **metadata
                    }
                )
            except Exception as e:
                logger.error("PBC 工作流执行失败", error=str(e))

        agent_type = self._determine_agent_type(agent_id, message)
        task = TaskDefinition(
            task_id=f"task_{int(hashlib.md5(message.content.encode()).hexdigest()[:8], 16)}",
            task_type=agent_type,
            description=message.content,
            input_data={"message": message.content, "metadata": metadata},
        )
        try:
            result = await self._dispatcher.dispatch(task)
            if result.error:
                logger.warning("Agent 层返回错误，回退到简单工作流", error=result.error)
                return await self._process_with_workflow(message, agent_id, metadata)
            response_content = result.output if result.output else "任务执行完成"
            return Message(
                session_id=message.session_id,
                role=MessageRole.ASSISTANT,
                content=str(response_content),
                metadata={
                    "agent_id": agent_id,
                    "agent_type": agent_type.value,
                    "task_id": result.task_id,
                    "duration_ms": result.duration_ms,
                    **metadata
                }
            )
        except Exception as e:
            logger.error("Agent 层处理失败，回退到简单工作流", error=str(e))
            return await self._process_with_workflow(message, agent_id, metadata)

    async def _process_with_workflow(
        self,
        message: Message,
        agent_id: str,
        metadata: Dict[str, Any]
    ) -> Message:
        """通过简单工作流处理消息（向后兼容）"""
        workflow_state = {
            "workflow_id": str(message.session_id),
            "messages": [
                {
                    "role": message.role.value,
                    "content": message.content,
                    "metadata": message.metadata
                }
            ],
            "metadata": {
                "agent_id": agent_id,
                **metadata
            }
        }
        result = await self._workflow.ainvoke(workflow_state)
        response_content = "Hello from the Orchestration Layer!"
        if result.get("messages"):
            last_message = result["messages"][-1]
            if last_message.get("role") == "assistant":
                response_content = last_message.get("content", response_content)
        return Message(
            session_id=message.session_id,
            role=MessageRole.ASSISTANT,
            content=response_content,
            metadata={
                "agent_id": agent_id,
                "workflow_id": result.get("workflow_id"),
                **metadata
            }
        )
