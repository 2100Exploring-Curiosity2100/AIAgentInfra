from typing import Any, Dict, List

import structlog

from agent_infra_agent.models import PBCPlan, PBCTask, PBCTaskStatus

logger = structlog.get_logger(__name__)


class Planner:
    """PBC 计划器，将任务分解为子任务并分析依赖关系"""

    def __init__(self):
        self._logger = logger.bind(component="Planner")

    async def plan(self, task_description: str) -> PBCPlan:
        """将任务描述分解为子任务列表"""
        subtasks = self._decompose(task_description)
        self._analyze_dependencies(subtasks)
        plan = PBCPlan(
            task_description=task_description,
            subtasks=subtasks,
            status="planned",
        )
        self._logger.info(
            "任务分解完成",
            plan_id=plan.plan_id,
            subtask_count=len(subtasks),
        )
        return plan

    def _decompose(self, task_description: str) -> List[PBCTask]:
        """将任务分解为子任务"""
        lower_desc = task_description.lower()

        if "api" in lower_desc or "接口" in lower_desc:
            subtasks = [
                PBCTask(description="定义 API 接口规范"),
                PBCTask(description="实现 API 路由处理"),
                PBCTask(description="添加请求验证逻辑"),
            ]
        elif "数据" in lower_desc or "data" in lower_desc:
            subtasks = [
                PBCTask(description="设计数据模型"),
                PBCTask(description="实现数据访问层"),
                PBCTask(description="添加数据验证"),
            ]
        else:
            subtasks = [
                PBCTask(description="分析需求并设计架构"),
                PBCTask(description="实现核心功能"),
                PBCTask(description="添加错误处理和边界检查"),
            ]

        return subtasks

    def _analyze_dependencies(self, subtasks: List[PBCTask]) -> Dict[str, Any]:
        """分析子任务之间的依赖关系"""
        dependency_map = {}
        for i, subtask in enumerate(subtasks):
            deps = []
            if i > 0:
                deps.append(subtasks[i - 1].task_id)
            dependency_map[subtask.task_id] = deps
        return dependency_map

    def _estimate_complexity(self, task: PBCTask) -> int:
        """估算任务复杂度"""
        desc = task.description.lower()
        complexity = 1
        complexity_keywords = ["复杂", "集成", "优化", "重构", "complex", "integrate", "optimize"]
        for keyword in complexity_keywords:
            if keyword in desc:
                complexity += 1
        return min(complexity, 5)
