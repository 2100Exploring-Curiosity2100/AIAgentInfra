from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel
import asyncio
import hashlib
import json
import structlog

logger = structlog.get_logger(__name__)


class TaskStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class SubTask(BaseModel):
    id: str
    description: str
    status: TaskStatus = TaskStatus.PENDING
    dependencies: List[str] = []
    result: Optional[Any] = None
    error: Optional[str] = None


class TaskPlan(BaseModel):
    id: str
    description: str
    subtasks: Dict[str, SubTask]
    status: TaskStatus = TaskStatus.PENDING


class TaskPlanner:
    """DeepAgents-style coordinator that handles task decomposition and execution."""

    def __init__(self, llm_router=None):
        self.plans: Dict[str, TaskPlan] = {}
        self._llm_router = llm_router

    def decompose_task(self, task_description: str) -> TaskPlan:
        """
        Decompose a complex task into subtasks.
        For testing purposes, this is a hardcoded planner.
        """
        # Generate a simple plan with mock subtasks
        # In a real implementation, this would use an LLM
        plan_id = f"plan_{int(hashlib.md5(task_description.encode()).hexdigest()[:8], 16)}"
        
        # Mock decomposition for testing
        lower_description = task_description.lower()
        if "write" in lower_description and "report" in lower_description:
            subtasks = {
                "research": SubTask(
                    id="research",
                    description="Research the topic",
                    dependencies=[],
                ),
                "outline": SubTask(
                    id="outline",
                    description="Create an outline",
                    dependencies=["research"],
                ),
                "draft": SubTask(
                    id="draft",
                    description="Write the draft",
                    dependencies=["outline"],
                ),
                "review": SubTask(
                    id="review",
                    description="Review and edit",
                    dependencies=["draft"],
                ),
            }
        elif "build" in lower_description and "project" in lower_description:
            subtasks = {
                "setup": SubTask(
                    id="setup",
                    description="Set up the project structure",
                    dependencies=[],
                ),
                "code": SubTask(
                    id="code",
                    description="Write the code",
                    dependencies=["setup"],
                ),
                "test": SubTask(
                    id="test",
                    description="Test the project",
                    dependencies=["code"],
                ),
                "deploy": SubTask(
                    id="deploy",
                    description="Deploy the project",
                    dependencies=["test"],
                ),
            }
        else:
            # Default decomposition for any other task
            subtasks = {
                "step1": SubTask(
                    id="step1",
                    description="Complete step 1",
                    dependencies=[],
                ),
                "step2": SubTask(
                    id="step2",
                    description="Complete step 2",
                    dependencies=["step1"],
                ),
                "step3": SubTask(
                    id="step3",
                    description="Complete step 3",
                    dependencies=["step2"],
                ),
            }

        plan = TaskPlan(
            id=plan_id,
            description=task_description,
            subtasks=subtasks,
        )
        
        self.plans[plan_id] = plan
        return plan

    async def decompose_task_with_llm(self, task_description: str) -> TaskPlan:
        """
        使用 LLM 进行任务分解。
        如果 LLM 路由器不可用，回退到硬编码的 decompose_task 方法。
        """
        if self._llm_router is None:
            logger.info("LLM 路由器不可用，回退到硬编码分解")
            return self.decompose_task(task_description)

        prompt = (
            "请将以下任务分解为若干子任务，以 JSON 格式返回。\n"
            "JSON 格式要求：\n"
            '{"subtasks": [{"id": "子任务ID", "description": "子任务描述", "dependencies": ["依赖的子任务ID"]}]}\n\n'
            f"任务：{task_description}\n\n"
            "请只返回 JSON，不要包含其他内容。"
        )

        try:
            response = await self._llm_router.generate(prompt)
            subtasks = self._parse_llm_response(response)
            if not subtasks:
                logger.warning("LLM 返回的子任务为空，回退到硬编码分解")
                return self.decompose_task(task_description)

            plan_id = f"plan_llm_{int(hashlib.md5(task_description.encode()).hexdigest()[:8], 16)}"
            subtask_dict = {}
            for st in subtasks:
                subtask_id = st.get("id", f"step_{len(subtask_dict) + 1}")
                subtask_dict[subtask_id] = SubTask(
                    id=subtask_id,
                    description=st.get("description", ""),
                    dependencies=st.get("dependencies", []),
                )

            plan = TaskPlan(
                id=plan_id,
                description=task_description,
                subtasks=subtask_dict,
            )
            self.plans[plan_id] = plan
            logger.info("LLM 任务分解完成", plan_id=plan_id, subtask_count=len(subtask_dict))
            return plan
        except Exception as e:
            logger.error("LLM 任务分解失败，回退到硬编码分解", error=str(e))
            return self.decompose_task(task_description)

    def _parse_llm_response(self, response: str) -> List[Dict[str, Any]]:
        """解析 LLM 返回的 JSON 响应"""
        try:
            # 尝试提取 JSON 内容（可能被 markdown 代码块包裹）
            json_str = response.strip()
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0].strip()
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0].strip()

            parsed = json.loads(json_str)
            if isinstance(parsed, dict) and "subtasks" in parsed:
                return parsed["subtasks"]
            elif isinstance(parsed, list):
                return parsed
            return []
        except (json.JSONDecodeError, IndexError, KeyError) as e:
            logger.warning("解析 LLM 响应失败", error=str(e))
            return []

    async def execute_plan(self, plan_id: str) -> TaskPlan:
        """
        Execute a task plan by running subtasks in order of dependencies.
        """
        if plan_id not in self.plans:
            raise ValueError(f"Plan with id {plan_id} not found")

        plan = self.plans[plan_id]
        plan.status = TaskStatus.IN_PROGRESS

        # Execute subtasks in topological order
        executed_subtasks = set()
        
        while len(executed_subtasks) < len(plan.subtasks):
            # Find subtasks that are ready to execute
            ready_subtasks = []
            for subtask_id, subtask in plan.subtasks.items():
                if subtask_id not in executed_subtasks:
                    # Check if all dependencies are completed
                    dependencies_completed = all(
                        dep_id in executed_subtasks and 
                        plan.subtasks[dep_id].status == TaskStatus.COMPLETED
                        for dep_id in subtask.dependencies
                    )
                    if dependencies_completed:
                        ready_subtasks.append(subtask_id)

            if not ready_subtasks:
                # No more subtasks can be executed, some dependencies might have failed
                break

            # Execute ready subtasks concurrently
            execution_tasks = []
            for subtask_id in ready_subtasks:
                execution_tasks.append(self._execute_subtask(plan, subtask_id))

            await asyncio.gather(*execution_tasks)

            # Mark executed subtasks
            executed_subtasks.update(ready_subtasks)

        # Determine overall plan status
        all_completed = all(
            subtask.status == TaskStatus.COMPLETED 
            for subtask in plan.subtasks.values()
        )
        any_failed = any(
            subtask.status == TaskStatus.FAILED 
            for subtask in plan.subtasks.values()
        )

        if all_completed:
            plan.status = TaskStatus.COMPLETED
        elif any_failed:
            plan.status = TaskStatus.FAILED
        else:
            plan.status = TaskStatus.PENDING

        return plan

    async def _execute_subtask(self, plan: TaskPlan, subtask_id: str):
        """
        Execute a single subtask.
        For testing purposes, this is a mock implementation.
        """
        subtask = plan.subtasks[subtask_id]
        subtask.status = TaskStatus.IN_PROGRESS

        # Mock execution with a small delay
        await asyncio.sleep(0.1)

        # Mock successful execution
        subtask.status = TaskStatus.COMPLETED
        subtask.result = f"Result for {subtask.description}"
