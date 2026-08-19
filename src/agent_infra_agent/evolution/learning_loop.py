from typing import Any

import structlog

from agent_infra_agent.evolution.experience_store import ExperienceStore

logger = structlog.get_logger(__name__)


class LearningLoop:
    """学习循环，从经验中提取教训并更新策略"""

    def __init__(self, experience_store: ExperienceStore):
        self._experience_store = experience_store
        self._strategies: dict[str, dict[str, Any]] = {}
        self._logger = logger.bind(component="LearningLoop")

    async def analyze(self, experiences: list[dict[str, Any]]) -> dict[str, Any]:
        """从经验中提取教训"""
        if not experiences:
            return {"lessons": [], "summary": "无经验数据可供分析"}

        successful = [e for e in experiences if e.get("result", {}).get("status") == "completed"]
        failed = [e for e in experiences if e.get("result", {}).get("status") == "failed"]

        lessons = []

        # 分析成功经验
        if successful:
            success_patterns = self._extract_patterns(successful)
            lessons.append({
                "type": "success_pattern",
                "description": f"发现 {len(successful)} 条成功执行模式",
                "patterns": success_patterns,
            })

        # 分析失败经验
        if failed:
            failure_patterns = self._extract_patterns(failed)
            lessons.append({
                "type": "failure_pattern",
                "description": f"发现 {len(failed)} 条失败执行模式",
                "patterns": failure_patterns,
            })

        summary = (
            f"共分析 {len(experiences)} 条经验，成功 {len(successful)} 条，失败 {len(failed)} 条"
        )
        self._logger.info(
            "经验分析完成", total=len(experiences), success=len(successful), failed=len(failed)
        )

        return {"lessons": lessons, "summary": summary}

    async def update_strategy(self, agent_id: str, lessons: dict[str, Any]) -> None:
        """根据教训更新 Agent 策略"""
        current_strategy = self._strategies.get(agent_id, {})
        current_strategy.update({
            "latest_lessons": lessons,
            "updated": True,
        })
        self._strategies[agent_id] = current_strategy
        self._logger.info("更新 Agent 策略", agent_id=agent_id)

    def _extract_patterns(self, experiences: list[dict[str, Any]]) -> list[str]:
        """从经验列表中提取模式"""
        patterns = []
        task_types = set()
        for exp in experiences:
            task_type = exp.get("task", {}).get("task_type", "unknown")
            task_types.add(task_type)
        for tt in task_types:
            patterns.append(f"任务类型 {tt} 的执行模式")
        return patterns
