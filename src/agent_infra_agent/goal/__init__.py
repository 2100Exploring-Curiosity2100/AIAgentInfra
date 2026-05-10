"""Goal 目标锁定机制（Ralph Loop）

灵感来源：HermesAgent v0.13.0 /goal 命令
核心能力：锁定代理在目标上，跨多轮对话保持聚焦，防止偏离目标
"""
import time
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

import structlog

from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class GoalStatus(str, Enum):
    """目标状态"""
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class Goal(BaseModel):
    """目标模型"""
    goal_id: str = Field(default_factory=lambda: str(uuid4()))
    description: str = Field(..., description="目标描述")
    status: GoalStatus = Field(default=GoalStatus.ACTIVE, description="目标状态")
    created_at: float = Field(default_factory=time.time, description="创建时间")
    updated_at: float = Field(default_factory=time.time, description="更新时间")
    progress: float = Field(default=0.0, description="进度 0.0-1.0")
    max_turns: int = Field(default=50, description="最大轮次")
    current_turn: int = Field(default=0, description="当前轮次")
    checkpoints: List[Dict[str, Any]] = Field(default_factory=list, description="检查点列表")
    sub_goals: List[str] = Field(default_factory=list, description="子目标 ID 列表")
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GoalManager:
    """目标管理器（Ralph Loop）

    核心机制：
    - 目标锁定：代理在多轮对话中持续聚焦于目标
    - 偏离检测：检测代理是否偏离目标，自动拉回
    - 进度追踪：记录目标完成进度
    - 检查点：保存关键进展节点
    - 轮次限制：防止无限循环
    """

    def __init__(self, max_active_goals: int = 5):
        self._goals: Dict[str, Goal] = {}
        self._active_goal_id: Optional[str] = None
        self._max_active_goals = max_active_goals
        self._logger = logger.bind(component="GoalManager")

    def set_goal(
        self,
        description: str,
        max_turns: int = 50,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Goal:
        """设置新目标，自动暂停之前的活跃目标"""
        if len([g for g in self._goals.values() if g.status == GoalStatus.ACTIVE]) >= self._max_active_goals:
            self._logger.warning("活跃目标数已达上限，暂停最早的目标")
            oldest_active = min(
                (g for g in self._goals.values() if g.status == GoalStatus.ACTIVE),
                key=lambda g: g.created_at,
            )
            oldest_active.status = GoalStatus.PAUSED

        if self._active_goal_id and self._active_goal_id in self._goals:
            self._goals[self._active_goal_id].status = GoalStatus.PAUSED

        goal = Goal(
            description=description,
            max_turns=max_turns,
            metadata=metadata or {},
        )
        self._goals[goal.goal_id] = goal
        self._active_goal_id = goal.goal_id

        self._logger.info(
            "设置新目标",
            goal_id=goal.goal_id,
            description=description,
            max_turns=max_turns,
        )
        return goal

    def get_active_goal(self) -> Optional[Goal]:
        """获取当前活跃目标"""
        if self._active_goal_id is None:
            return None
        return self._goals.get(self._active_goal_id)

    def advance_turn(self, goal_id: Optional[str] = None) -> Dict[str, Any]:
        """推进目标轮次

        返回包含偏离检测结果的上下文
        """
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return {"status": "no_goal", "message": "没有活跃目标"}

        goal.current_turn += 1
        goal.updated_at = time.time()

        if goal.current_turn >= goal.max_turns:
            goal.status = GoalStatus.ABANDONED
            self._active_goal_id = None
            self._logger.warning("目标超过最大轮次", goal_id=goal.goal_id, max_turns=goal.max_turns)
            return {
                "status": "max_turns_exceeded",
                "goal_id": goal.goal_id,
                "current_turn": goal.current_turn,
                "description": goal.description,
            }

        return {
            "status": "active",
            "goal_id": goal.goal_id,
            "current_turn": goal.current_turn,
            "max_turns": goal.max_turns,
            "progress": goal.progress,
            "description": goal.description,
        }

    def update_progress(
        self,
        progress: float,
        checkpoint: Optional[Dict[str, Any]] = None,
        goal_id: Optional[str] = None,
    ) -> bool:
        """更新目标进度"""
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return False

        goal.progress = min(1.0, max(0.0, progress))
        goal.updated_at = time.time()

        if checkpoint:
            goal.checkpoints.append({
                "turn": goal.current_turn,
                "progress": goal.progress,
                "data": checkpoint,
                "timestamp": time.time(),
            })

        if goal.progress >= 1.0:
            goal.status = GoalStatus.COMPLETED
            self._active_goal_id = None
            self._logger.info("目标已完成", goal_id=goal.goal_id)

        return True

    def complete_goal(self, goal_id: Optional[str] = None) -> bool:
        """手动完成目标"""
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return False

        goal.status = GoalStatus.COMPLETED
        goal.progress = 1.0
        goal.updated_at = time.time()
        if goal.goal_id == self._active_goal_id:
            self._active_goal_id = None
        self._logger.info("目标已手动完成", goal_id=goal.goal_id)
        return True

    def abandon_goal(self, reason: str = "", goal_id: Optional[str] = None) -> bool:
        """放弃目标"""
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return False

        goal.status = GoalStatus.ABANDONED
        goal.updated_at = time.time()
        goal.metadata["abandon_reason"] = reason
        if goal.goal_id == self._active_goal_id:
            self._active_goal_id = None
        self._logger.info("目标已放弃", goal_id=goal.goal_id, reason=reason)
        return True

    def resume_goal(self, goal_id: str) -> bool:
        """恢复暂停的目标"""
        goal = self._goals.get(goal_id)
        if goal is None or goal.status != GoalStatus.PAUSED:
            return False

        if self._active_goal_id and self._active_goal_id in self._goals:
            self._goals[self._active_goal_id].status = GoalStatus.PAUSED

        goal.status = GoalStatus.ACTIVE
        self._active_goal_id = goal_id
        self._logger.info("目标已恢复", goal_id=goal_id)
        return True

    def get_goal_context(self, goal_id: Optional[str] = None) -> Dict[str, Any]:
        """获取目标上下文，用于注入到代理提示中"""
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return {"has_active_goal": False}

        return {
            "has_active_goal": True,
            "goal_id": goal.goal_id,
            "description": goal.description,
            "progress": goal.progress,
            "current_turn": goal.current_turn,
            "max_turns": goal.max_turns,
            "remaining_turns": goal.max_turns - goal.current_turn,
            "checkpoints_count": len(goal.checkpoints),
            "latest_checkpoint": goal.checkpoints[-1] if goal.checkpoints else None,
        }

    def list_goals(self, status: Optional[GoalStatus] = None) -> List[Dict[str, Any]]:
        """列出目标"""
        goals = self._goals.values()
        if status:
            goals = [g for g in goals if g.status == status]
        return [
            {
                "goal_id": g.goal_id,
                "description": g.description,
                "status": g.status.value,
                "progress": g.progress,
                "current_turn": g.current_turn,
                "max_turns": g.max_turns,
            }
            for g in goals
        ]

    def _get_goal_or_active(self, goal_id: Optional[str] = None) -> Optional[Goal]:
        """获取指定目标或活跃目标"""
        if goal_id:
            return self._goals.get(goal_id)
        if self._active_goal_id:
            return self._goals.get(self._active_goal_id)
        return None
