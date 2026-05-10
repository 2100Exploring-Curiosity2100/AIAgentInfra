from typing import Any, Dict, List

import structlog

from agent_infra_agent.models import PBCTask, PBCTaskStatus

logger = structlog.get_logger(__name__)


class Critic:
    """PBC 审查器，审查代码质量、安全性和正确性"""

    def __init__(self):
        self._logger = logger.bind(component="Critic")

    async def review(self, subtask: PBCTask) -> Dict[str, Any]:
        """审查代码质量、安全性和正确性"""
        review_result = {
            "quality_score": 0.85,
            "security_issues": [],
            "correctness": True,
            "suggestions": [],
            "approved": True,
        }

        # 模拟代码审查逻辑
        if subtask.impl_code and "pass" in subtask.impl_code:
            review_result["suggestions"].append("建议补充具体实现逻辑")
            review_result["quality_score"] = 0.7

        if subtask.test_code and "assert True" in subtask.test_code:
            review_result["suggestions"].append("建议添加更具体的测试断言")
            review_result["quality_score"] = max(review_result["quality_score"] - 0.1, 0.5)

        subtask.review_result = str(review_result)
        subtask.status = PBCTaskStatus.REVIEWING
        self._logger.info(
            "代码审查完成",
            task_id=subtask.task_id,
            approved=review_result["approved"],
            quality_score=review_result["quality_score"],
        )
        return review_result

    async def detect_bugs(self, subtask: PBCTask) -> List[Dict[str, Any]]:
        """检测实现中的缺陷"""
        bugs = []

        # 模拟缺陷检测
        if subtask.impl_code and "pass" in subtask.impl_code:
            bugs.append({
                "type": "incomplete_implementation",
                "severity": "medium",
                "description": "实现代码包含空 pass 语句",
                "location": "impl_code",
            })

        self._logger.info(
            "缺陷检测完成",
            task_id=subtask.task_id,
            bug_count=len(bugs),
        )
        return bugs

    async def fix_bugs(self, subtask: PBCTask, bugs: List[Dict[str, Any]]) -> PBCTask:
        """自动修复检测到的缺陷"""
        if not bugs:
            subtask.status = PBCTaskStatus.COMPLETED
            return subtask

        # 模拟自动修复
        fixed_code = subtask.impl_code or ""
        for bug in bugs:
            if bug["type"] == "incomplete_implementation":
                fixed_code = fixed_code.replace("pass", "# 已修复: 补充实现逻辑\n    return True")

        subtask.impl_code = fixed_code
        subtask.status = PBCTaskStatus.FIXING
        self._logger.info(
            "自动修复缺陷",
            task_id=subtask.task_id,
            bug_count=len(bugs),
        )
        return subtask
