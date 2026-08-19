"""Goal 目标锁定机制（Ralph Loop）

灵感来源：HermesAgent v0.20.3 /goal 命令
核心能力：锁定代理在目标上，跨多轮对话保持聚焦，防止偏离目标

上游演进参考（v0.13.0 → v0.20.3）：
- v0.18.0：/goal 支持完成契约与 pre_verify 钩子，代理自验证工作成果
- v0.19.0：智能审批默认开启，支持用户拒绝规则
- v0.20.0：中途重定向纠正（不中断目标即可修正方向）
"""
import time
from enum import Enum
from typing import Any
from uuid import uuid4

import structlog
from pydantic import BaseModel, Field

from agent_infra_orchestration.observability.metrics import (
    increment_goal_completed_counter,
    increment_goal_set_counter,
)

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
    checkpoints: list[dict[str, Any]] = Field(default_factory=list, description="检查点列表")
    sub_goals: list[str] = Field(default_factory=list, description="子目标 ID 列表")
    # 完成契约（HermesAgent v0.18.0 特性）：完成目标前必须满足的校验条件
    completion_contract: dict[str, Any] | None = Field(
        default=None,
        description="完成契约：如 {'min_progress': 1.0, 'required_checkpoints': 2, 'must_contain': ['报告']}",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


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
        self._goals: dict[str, Goal] = {}
        self._active_goal_id: str | None = None
        self._max_active_goals = max_active_goals
        self._logger = logger.bind(component="GoalManager")

    def update_config(self, max_active_goals: int | None = None) -> None:
        """O7 热更新：更新目标管理运行参数

        仅更新显式传入的参数；未传参数保持不变。
        """
        if max_active_goals is not None:
            self._max_active_goals = max(1, max_active_goals)
            self._logger.info("Goal 最大活跃目标数已热更新", max_active_goals=self._max_active_goals)

    def set_goal(
        self,
        description: str,
        max_turns: int = 50,
        metadata: dict[str, Any] | None = None,
    ) -> Goal:
        """设置新目标，自动暂停之前的活跃目标

        若活跃目标数已达上限，循环暂停最早的活跃目标，直到为新目标腾出位置
        （保留 max_active_goals - 1 个活跃，新目标占用 1 个），避免超限。
        """
        active_goals = [g for g in self._goals.values() if g.status == GoalStatus.ACTIVE]
        # 暂停到仅剩 (max_active_goals - 1) 个活跃，给新目标留 1 个位置
        while len(active_goals) >= self._max_active_goals:
            oldest = min(active_goals, key=lambda g: g.created_at)
            oldest.status = GoalStatus.PAUSED
            active_goals.remove(oldest)
            self._logger.warning(
                "活跃目标数已达上限，暂停最早的目标",
                paused_goal_id=oldest.goal_id,
                max_active_goals=self._max_active_goals,
            )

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
        # O5 可观测性：目标设置计数
        increment_goal_set_counter()
        return goal

    def get_active_goal(self) -> Goal | None:
        """获取当前活跃目标"""
        if self._active_goal_id is None:
            return None
        return self._goals.get(self._active_goal_id)

    def advance_turn(self, goal_id: str | None = None) -> dict[str, Any]:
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
        checkpoint: dict[str, Any] | None = None,
        goal_id: str | None = None,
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

    def set_completion_contract(
        self, contract: dict[str, Any], goal_id: str | None = None
    ) -> bool:
        """设置完成契约（HermesAgent v0.18.0 特性）

        契约支持的条件键：
        - min_progress: 完成前必须达到的最低进度（默认 1.0）
        - required_checkpoints: 必须存在的检查点数量
        - must_contain: 目标描述或检查点数据中必须包含的关键词列表
        """
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return False
        goal.completion_contract = contract
        self._logger.info("已设置完成契约", goal_id=goal.goal_id, contract=contract)
        return True

    def pre_verify(self, goal_id: str | None = None) -> dict[str, Any]:
        """完成前自验证（HermesAgent v0.18.0 pre_verify 钩子）

        在不改变目标状态的前提下，校验是否满足完成契约，
        返回 {"passed": bool, "violations": [...], "checks": {...}}。
        """
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return {"passed": False, "violations": ["no_goal"], "checks": {}}

        contract = goal.completion_contract or {}
        if not contract:
            return {"passed": True, "violations": [], "checks": {"no_contract": True}}

        violations: list[str] = []
        checks: dict[str, Any] = {}

        # 1. 最低进度校验
        min_progress = contract.get("min_progress", 1.0)
        checks["min_progress"] = {"required": min_progress, "actual": goal.progress}
        if goal.progress < min_progress:
            violations.append(
                f"progress {goal.progress} 低于契约要求 {min_progress}"
            )

        # 2. 必需检查点数量校验
        required_checkpoints = contract.get("required_checkpoints", 0)
        checks["required_checkpoints"] = {
            "required": required_checkpoints,
            "actual": len(goal.checkpoints),
        }
        if len(goal.checkpoints) < required_checkpoints:
            violations.append(
                f"检查点数量 {len(goal.checkpoints)} 少于契约要求 {required_checkpoints}"
            )

        # 3. 关键词包含校验
        must_contain = contract.get("must_contain", [])
        if must_contain:
            haystack = " ".join(
                [goal.description]
                + [str(cp.get("data", "")) for cp in goal.checkpoints]
            )
            missing = [kw for kw in must_contain if kw not in haystack]
            checks["must_contain"] = {"required": must_contain, "missing": missing}
            if missing:
                violations.append(f"缺少必需关键词: {missing}")

        passed = len(violations) == 0
        result = {"passed": passed, "violations": violations, "checks": checks}
        if not passed:
            self._logger.warning(
                "目标完成前自验证未通过", goal_id=goal.goal_id, violations=violations
            )
        else:
            self._logger.info("目标完成前自验证通过", goal_id=goal.goal_id)
        return result

    def complete_goal(self, goal_id: str | None = None) -> bool:
        """手动完成目标

        若设置了完成契约，会先执行 pre_verify 自验证，未通过则拒绝完成并返回 False。
        """
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return False

        # 完成契约校验（HermesAgent v0.18.0 完成契约特性）
        if goal.completion_contract:
            verification = self.pre_verify(goal.goal_id)
            if not verification["passed"]:
                self._logger.warning(
                    "目标未完成契约，拒绝标记完成",
                    goal_id=goal.goal_id,
                    violations=verification["violations"],
                )
                return False

        goal.status = GoalStatus.COMPLETED
        goal.progress = 1.0
        goal.updated_at = time.time()
        if goal.goal_id == self._active_goal_id:
            self._active_goal_id = None
        self._logger.info("目标已手动完成", goal_id=goal.goal_id)
        # O5 可观测性：目标完成计数
        increment_goal_completed_counter()
        return True

    def redirect_goal(
        self,
        new_description: str,
        reset_progress: bool = False,
        keep_checkpoints: bool = True,
        goal_id: str | None = None,
    ) -> bool:
        """中途重定向纠正（HermesAgent v0.20.0 特性）

        在不中断目标（保持 ACTIVE 状态、不重置轮次）的前提下修正方向：
        - 更新目标描述为新方向
        - 在 metadata.redirects 中记录重定向轨迹（便于审计/回溯）
        - reset_progress=True 时回退进度到 0；否则保留当前进度
        - keep_checkpoints=False 时清空已达成检查点（默认保留，作为历史上下文）
        """
        goal = self._get_goal_or_active(goal_id)
        if goal is None:
            return False
        if goal.status != GoalStatus.ACTIVE:
            self._logger.warning(
                "仅活跃目标可重定向", goal_id=goal.goal_id, status=goal.status.value
            )
            return False

        old_description = goal.description
        goal.description = new_description
        goal.updated_at = time.time()

        if reset_progress:
            goal.progress = 0.0
        if not keep_checkpoints:
            goal.checkpoints = []

        history = goal.metadata.setdefault("redirects", [])
        history.append({
            "from": old_description,
            "to": new_description,
            "reset_progress": reset_progress,
            "progress_at_redirect": goal.progress,
            "turn": goal.current_turn,
            "timestamp": time.time(),
        })
        goal.metadata["redirect_count"] = len(history)

        self._logger.info(
            "目标已中途重定向（不中断）",
            goal_id=goal.goal_id,
            from_desc=old_description,
            to_desc=new_description,
            reset_progress=reset_progress,
        )
        return True

    def abandon_goal(self, reason: str = "", goal_id: str | None = None) -> bool:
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

    def get_goal_context(self, goal_id: str | None = None) -> dict[str, Any]:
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

    def list_goals(self, status: GoalStatus | None = None) -> list[dict[str, Any]]:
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

    def _get_goal_or_active(self, goal_id: str | None = None) -> Goal | None:
        """获取指定目标或活跃目标"""
        if goal_id:
            return self._goals.get(goal_id)
        if self._active_goal_id:
            return self._goals.get(self._active_goal_id)
        return None
