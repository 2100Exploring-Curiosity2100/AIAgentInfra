import hashlib
from typing import Any

import structlog

from agent_infra_access.models import Message, MessageRole
from agent_infra_access.routing.engine import DownstreamService

from .workflows.simple_linear import create_simple_linear_workflow

try:
    from agent_infra_agent.models import AgentType, TaskDefinition
    from agent_infra_agent.pbc.workflow import PBCWorkflow
    from agent_infra_agent.sub_agents.dispatcher import SubAgentDispatcher
    _AGENT_LAYER_AVAILABLE = True
except ImportError:
    _AGENT_LAYER_AVAILABLE = False

logger = structlog.get_logger(__name__)


def _action_value(action: Any) -> str:
    """提取拦截动作的字符串值（兼容枚举与字符串）"""
    return str(getattr(action, "value", action))


class OrchestrationService(DownstreamService):
    def __init__(
        self,
        use_agent_layer: bool = True,
        interceptor: Any | None = None,
        guardrails: Any | None = None,
    ):
        self._use_agent_layer = use_agent_layer
        # 确定性拦截器与 AI 安全围栏（可选注入，默认 None 时行为完全不变）
        self._interceptor = interceptor
        self._guardrails = guardrails
        self._workflow = create_simple_linear_workflow().compile()
        self._dispatcher: SubAgentDispatcher | None = None
        self._pbc_workflow: PBCWorkflow | None = None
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
        metadata: dict[str, Any]
    ) -> Message:
        # 钩子采用 getattr 防御读取：兼容外部替换 __init__ 的场景（如测试 mock）
        interceptor = getattr(self, "_interceptor", None)
        guardrails = getattr(self, "_guardrails", None)
        # 前置确定性拦截：deny/fallback/review 直接返回确定性响应，不进入 AI 处理
        # 防护层自身异常一律隔离，不得让安全钩子的内部错误变成整体请求失败
        if interceptor is not None:
            try:
                pre_decision = await interceptor.pre_check(
                    {"content": message.content, "agent_id": agent_id, "metadata": metadata}
                )
                if pre_decision.action != "allow":
                    logger.warning(
                        "前置确定性拦截命中",
                        action=_action_value(pre_decision.action),
                        reason=pre_decision.reason,
                    )
                    return self._build_intercepted_response(
                        message, agent_id, metadata, pre_decision
                    )
            except Exception as e:
                logger.error("前置确定性拦截执行异常，按放行继续处理", error=str(e))

        if self._use_agent_layer and self._dispatcher is not None:
            response = await self._process_with_agent_layer(message, agent_id, metadata)
        else:
            response = await self._process_with_workflow(message, agent_id, metadata)

        # 出向安全围栏：输出过滤（净化/脱敏）→ 合规审查；异常时保留原始响应
        if guardrails is not None:
            original_content = response.content
            try:
                outbound = await guardrails.check_outbound(response.content)
                response.content = outbound.text
                if not outbound.allowed:
                    logger.warning("出向安全围栏拦截", violations=outbound.violations)
                    response.content = "响应内容未通过安全审查，已被拦截。"
                    response.metadata["guardrail_blocked"] = True
                    response.metadata["guardrail_violations"] = list(outbound.violations)
            except Exception as e:
                response.content = original_content
                logger.error("出向安全围栏执行异常，保留原始响应", error=str(e))

        # 后置确定性复核：不通过则替换为确定性兜底响应；异常时按通过处理
        if interceptor is not None:
            try:
                post_decision = await interceptor.post_check(response.content)
                if post_decision.action in ("deny", "fallback"):
                    logger.warning(
                        "后置确定性复核不通过，启用兜底响应",
                        action=_action_value(post_decision.action),
                        reason=post_decision.reason,
                    )
                    response.content = (
                        post_decision.fallback_response
                        or "AI 输出未通过确定性复核，已启用兜底响应。"
                    )
                    response.metadata["post_check_action"] = _action_value(post_decision.action)
                    response.metadata["decision_chain"] = list(post_decision.decision_chain)
            except Exception as e:
                logger.error("后置确定性复核执行异常，按通过处理", error=str(e))
        return response

    def _build_intercepted_response(
        self,
        message: Message,
        agent_id: str,
        metadata: dict[str, Any],
        decision: Any,
    ) -> Message:
        """根据前置拦截决策构造确定性响应"""
        if decision.action == "review":
            content = "该请求需要人工审核，已转交人工处理。"
        else:
            content = decision.fallback_response or "该请求已被确定性规则拦截。"
        return Message(
            session_id=message.session_id,
            role=MessageRole.ASSISTANT,
            content=content,
            metadata={
                "agent_id": agent_id,
                "intercepted": True,
                "intercept_action": _action_value(decision.action),
                "intercept_reason": decision.reason,
                "decision_chain": list(decision.decision_chain),
                **metadata,
            },
        )

    async def _process_with_agent_layer(
        self,
        message: Message,
        agent_id: str,
        metadata: dict[str, Any]
    ) -> Message:
        """通过 Agent 层处理消息"""
        if self._should_use_pbc(agent_id, message) and self._pbc_workflow is not None:
            try:
                plan = await self._pbc_workflow.execute(message.content)
                response_content = (
                    f"PBC 工作流执行完成。计划ID: {plan.plan_id}，状态: {plan.status}\n"
                )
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
        metadata: dict[str, Any]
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
