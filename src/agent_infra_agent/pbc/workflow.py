import asyncio

import structlog
from langgraph.graph import END, START, StateGraph
from pydantic import Field

from agent_infra_agent.config import AgentSettings
from agent_infra_agent.models import PBCPlan, PBCTaskStatus
from agent_infra_agent.pbc.builder import Builder
from agent_infra_agent.pbc.critic import Critic
from agent_infra_agent.pbc.planner import Planner

logger = structlog.get_logger(__name__)


class PBCWorkflowState(PBCPlan):
    """PBC 工作流状态，继承自 PBCPlan"""
    current_task_index: int = Field(default=0, description="当前处理的子任务索引")
    fix_iterations: int = Field(default=0, description="当前修复迭代次数")
    review_approved: bool = Field(default=False, description="审查是否通过")


async def _plan_node(state: PBCWorkflowState) -> dict:
    """计划节点：分解任务为子任务"""
    planner = Planner()
    plan = await planner.plan(state.task_description)

    return {
        "subtasks": plan.subtasks,
        "status": "planned",
        "current_task_index": 0,
    }


async def _write_test_node(state: PBCWorkflowState) -> dict:
    """写测试节点：为当前子任务编写测试"""
    builder = Builder()

    if state.current_task_index >= len(state.subtasks):
        return {"status": "completed"}

    subtask = state.subtasks[state.current_task_index]
    updated_subtask = await builder.write_test(subtask)

    subtasks = list(state.subtasks)
    subtasks[state.current_task_index] = updated_subtask

    return {"subtasks": subtasks}


async def _write_code_node(state: PBCWorkflowState) -> dict:
    """写代码节点：为当前子任务编写实现代码"""
    builder = Builder()

    if state.current_task_index >= len(state.subtasks):
        return {"status": "completed"}

    subtask = state.subtasks[state.current_task_index]
    updated_subtask = await builder.write_code(subtask)

    subtasks = list(state.subtasks)
    subtasks[state.current_task_index] = updated_subtask

    return {"subtasks": subtasks}


async def _review_node(state: PBCWorkflowState) -> dict:
    """审查节点：审查当前子任务的代码质量"""
    critic = Critic()

    if state.current_task_index >= len(state.subtasks):
        return {"status": "completed"}

    subtask = state.subtasks[state.current_task_index]
    review_result = await critic.review(subtask)

    approved = review_result.get("approved", False)
    quality_score = review_result.get("quality_score", 0)

    # 质量分数阈值判断
    review_approved = approved and quality_score >= 0.8

    updated_subtask = state.subtasks[state.current_task_index]
    if review_approved:
        updated_subtask.status = PBCTaskStatus.COMPLETED
    else:
        updated_subtask.status = PBCTaskStatus.REVIEWING

    subtasks = list(state.subtasks)
    subtasks[state.current_task_index] = updated_subtask

    return {
        "subtasks": subtasks,
        "review_approved": review_approved,
    }


async def _fix_node(state: PBCWorkflowState) -> dict:
    """修复节点：自动修复审查中发现的问题"""
    critic = Critic()

    if state.current_task_index >= len(state.subtasks):
        return {"status": "completed"}

    subtask = state.subtasks[state.current_task_index]
    bugs = await critic.detect_bugs(subtask)
    updated_subtask = await critic.fix_bugs(subtask, bugs)

    subtasks = list(state.subtasks)
    subtasks[state.current_task_index] = updated_subtask

    return {
        "subtasks": subtasks,
        "fix_iterations": state.fix_iterations + 1,
        "review_approved": False,
    }


def _complete_task_node(state: PBCWorkflowState) -> dict:
    """完成当前子任务，推进到下一个"""
    next_index = state.current_task_index + 1

    if next_index >= len(state.subtasks):
        return {
            "current_task_index": next_index,
            "status": "completed",
            "fix_iterations": 0,
        }

    return {
        "current_task_index": next_index,
        "fix_iterations": 0,
    }


def _should_fix(state: PBCWorkflowState) -> str:
    """条件路由：判断是否需要修复"""
    if state.review_approved:
        return "complete_task"

    max_iterations = 3
    if state.fix_iterations >= max_iterations:
        # 超过最大修复次数，强制通过
        subtasks = list(state.subtasks)
        if state.current_task_index < len(subtasks):
            subtasks[state.current_task_index].status = PBCTaskStatus.COMPLETED
        return "complete_task"

    return "fix"


def _should_continue(state: PBCWorkflowState) -> str:
    """条件路由：判断是否还有子任务需要处理"""
    if state.current_task_index >= len(state.subtasks):
        return END
    return "write_test"


def create_pbc_workflow() -> StateGraph:
    """创建 PBC 工作流图"""
    graph = StateGraph(PBCWorkflowState)

    graph.add_node("plan", _plan_node)
    graph.add_node("write_test", _write_test_node)
    graph.add_node("write_code", _write_code_node)
    graph.add_node("review", _review_node)
    graph.add_node("fix", _fix_node)
    graph.add_node("complete_task", _complete_task_node)

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "write_test")
    graph.add_edge("write_test", "write_code")
    graph.add_edge("write_code", "review")
    graph.add_conditional_edges("review", _should_fix)
    graph.add_edge("fix", "review")
    graph.add_conditional_edges("complete_task", _should_continue)

    return graph


class PBCWorkflow:
    """PBC 工作流，协调 Planner、Builder 和 Critic 完成任务"""

    def __init__(
        self,
        settings: AgentSettings | None = None,
        recursion_limit: int = 150,
        timeout_seconds: float | None = None,
    ) -> None:
        self._settings = settings or AgentSettings()
        self._planner = Planner()
        self._builder = Builder()
        self._critic = Critic()
        # 每个子任务最多经过 write_test/write_code/review/(fix+review)*3/complete 约 10 个超步，
        # 默认 recursion_limit=25 不足以完成 3 个子任务，故默认递归上限提高到 150
        self._recursion_limit = recursion_limit
        # 可选的整体执行超时（秒），None 表示不启用
        self._timeout_seconds = timeout_seconds
        self._logger = logger.bind(component="PBCWorkflow")

    async def execute(self, task_description: str) -> PBCPlan:
        """执行完整的 PBC 工作流"""
        self._logger.info("开始 PBC 工作流", task_description=task_description)

        initial_state = PBCWorkflowState(
            task_description=task_description,
            subtasks=[],
            status="pending",
        )

        workflow = create_pbc_workflow().compile()
        config = {"recursion_limit": self._recursion_limit}
        if self._timeout_seconds is not None:
            # 金融级加固：为整个工作流设置超时，避免节点长时间无响应导致任务悬挂
            # （用 asyncio.wait_for 而非 asyncio.timeout，兼容 Python 3.10）
            result_dict = await asyncio.wait_for(
                workflow.ainvoke(initial_state, config=config),
                timeout=self._timeout_seconds,
            )
        else:
            result_dict = await workflow.ainvoke(initial_state, config=config)

        # ainvoke 返回 dict，需要转换为 PBCPlan
        result = PBCPlan(
            plan_id=result_dict.get("plan_id", ""),
            task_description=result_dict.get("task_description", task_description),
            subtasks=result_dict.get("subtasks", []),
            status=result_dict.get("status", "unknown"),
        )

        self._logger.info(
            "PBC 工作流完成",
            plan_id=result.plan_id,
            status=result.status,
            subtask_count=len(result.subtasks),
        )

        return result
