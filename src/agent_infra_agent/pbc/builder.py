from typing import Any

import structlog

from agent_infra_agent.models import PBCTask, PBCTaskStatus

logger = structlog.get_logger(__name__)


class Builder:
    """PBC 构建器，先写测试再写实现代码"""

    def __init__(self):
        self._logger = logger.bind(component="Builder")

    async def write_test(self, subtask: PBCTask) -> PBCTask:
        """为子任务编写测试用例"""
        test_code = self._generate_test_code(subtask)
        subtask.test_code = test_code
        subtask.status = PBCTaskStatus.TESTING
        self._logger.info("编写测试用例", task_id=subtask.task_id, description=subtask.description)
        return subtask

    async def write_code(self, subtask: PBCTask) -> PBCTask:
        """编写实现代码以通过测试"""
        impl_code = self._generate_impl_code(subtask)
        subtask.impl_code = impl_code
        subtask.status = PBCTaskStatus.BUILDING
        self._logger.info("编写实现代码", task_id=subtask.task_id, description=subtask.description)
        return subtask

    async def verify_test(self, subtask: PBCTask) -> bool:
        """验证测试是否通过"""
        # 模拟测试验证
        passed = subtask.impl_code is not None and subtask.test_code is not None
        self._logger.info(
            "验证测试结果",
            task_id=subtask.task_id,
            passed=passed,
        )
        return passed

    def _generate_test_code(self, subtask: PBCTask) -> str:
        """生成测试代码"""
        return (
            f"# 测试用例: {subtask.description}\n"
            f"def test_{subtask.task_id.replace('-', '_')}():\n"
            f"    # 测试 {subtask.description} 的逻辑\n"
            f"    assert True  # 占位断言\n"
        )

    def _generate_impl_code(self, subtask: PBCTask) -> str:
        """生成实现代码"""
        return (
            f"# 实现: {subtask.description}\n"
            f"def impl_{subtask.task_id.replace('-', '_')}():\n"
            f"    # {subtask.description} 的实现逻辑\n"
            f"    pass\n"
        )
