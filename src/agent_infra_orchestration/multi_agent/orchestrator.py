"""多 Agent 协作编排门面模块

组合 TaskDispatcher / StateCoordinator / ConflictResolver，提供一站式协作入口
run_collaboration：分发 → 收集结果 → 状态合并 → 冲突消解 → 汇总结果。
"""

from collections.abc import Sequence
from typing import Any

import structlog
from pydantic import BaseModel, Field

from ..coordinator.planner import TaskStatus
from .conflict_resolver import ConflictResolution, ConflictResolver, LastWriteWinsResolver
from .coordinator import StateConflict, StateCoordinator
from .dispatcher import CollaborativeAgent, DispatchTask, TaskDispatcher

logger = structlog.get_logger(__name__)


class CollaborationResult(BaseModel):
    """多 Agent 协作汇总结果"""

    plan_id: str = Field(..., description="协作计划 ID")
    status: TaskStatus = Field(..., description="协作整体状态")
    task_results: dict[str, Any] = Field(
        default_factory=dict, description="各任务执行结果（task_id -> result）"
    )
    task_statuses: dict[str, TaskStatus] = Field(
        default_factory=dict, description="各任务最终状态（task_id -> status）"
    )
    conflicts: list[StateConflict] = Field(
        default_factory=list, description="状态合并检测到的冲突记录"
    )
    resolutions: list[ConflictResolution] = Field(
        default_factory=list, description="冲突消解结果列表"
    )
    final_state: dict[str, Any] = Field(
        default_factory=dict, description="消解后的最终共享状态快照"
    )


class MultiAgentOrchestrator:
    """多 Agent 编排门面：组合分发器、状态协调器与冲突消解器"""

    def __init__(
        self,
        dispatcher: TaskDispatcher | None = None,
        coordinator: StateCoordinator | None = None,
        resolver: ConflictResolver | None = None,
    ) -> None:
        self.dispatcher = dispatcher or TaskDispatcher()
        self.coordinator = coordinator or StateCoordinator()
        self.resolver = resolver or LastWriteWinsResolver()

    async def run_collaboration(
        self,
        tasks: Sequence[DispatchTask],
        agents: Sequence[CollaborativeAgent],
    ) -> CollaborationResult:
        """执行一轮完整协作：分发 → 收集结果 → 状态合并 → 冲突消解 → 汇总"""
        logger.info("多 Agent 协作开始", task_count=len(tasks), agent_count=len(agents))
        plan = await self.dispatcher.dispatch_dag(tasks, agents)

        agent_states: dict[str, dict[str, Any]] = {}
        for agent in agents:
            updates = agent.state_updates()
            if updates:
                agent_states[agent.agent_id] = updates
        conflicts = self.coordinator.merge_states(agent_states)

        resolutions: list[ConflictResolution] = []
        for conflict in conflicts:
            resolution = await self.resolver.resolve(conflict)
            self.coordinator.write_field(
                resolution.field, resolution.value, resolution.winner_id
            )
            resolutions.append(resolution)

        result = CollaborationResult(
            plan_id=plan.id,
            status=plan.status,
            task_results={
                task_id: subtask.result for task_id, subtask in plan.subtasks.items()
            },
            task_statuses={
                task_id: subtask.status for task_id, subtask in plan.subtasks.items()
            },
            conflicts=conflicts,
            resolutions=resolutions,
            final_state=self.coordinator.snapshot(),
        )
        logger.info(
            "多 Agent 协作完成",
            plan_id=plan.id,
            status=plan.status.value,
            conflict_count=len(conflicts),
        )
        return result
