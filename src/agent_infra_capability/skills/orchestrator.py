import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from pydantic import BaseModel, Field

from ..models import SkillDefinition
from .registry import SkillRegistry

logger = structlog.get_logger(__name__)

SkillExecutor = Callable[[SkillDefinition, dict[str, Any]], Awaitable[Any]]


class SkillExecutionResult(BaseModel):
    """技能执行结果"""
    skill_name: str = Field(..., description="技能名称")
    success: bool = Field(..., description="是否执行成功")
    output: Any = Field(default=None, description="执行输出")
    error: str | None = Field(default=None, description="错误信息")
    duration_ms: float = Field(default=0.0, description="执行耗时（毫秒）")
    attempts: int = Field(default=0, description="实际尝试次数")


class SkillStep(BaseModel):
    """技能编排步骤"""
    skill_name: str = Field(..., description="技能名称")
    depends_on: list[str] = Field(default_factory=list, description="依赖的上游技能名称列表")
    retry: int = Field(default=0, description="失败重试次数")
    skip_on_failure: bool = Field(default=False, description="失败时是否跳过而非中止")


class SkillChain:
    """技能链，按顺序执行一组技能步骤"""

    def __init__(self, steps: list[SkillStep] | None = None):
        self.steps: list[SkillStep] = list(steps) if steps else []

    def add(self, step: SkillStep) -> "SkillChain":
        """追加一个步骤，支持链式调用"""
        self.steps.append(step)
        return self


class SkillDAG:
    """技能依赖图，支持拓扑排序与同层并行执行"""

    def __init__(self, steps: list[SkillStep] | None = None):
        self.steps: list[SkillStep] = list(steps) if steps else []

    def add(self, step: SkillStep) -> "SkillDAG":
        """追加一个节点，支持链式调用"""
        self.steps.append(step)
        return self

    def topological_layers(self) -> list[list[SkillStep]]:
        """按依赖关系分层拓扑排序，检测到环时抛出 ValueError"""
        steps_by_name: dict[str, SkillStep] = {step.skill_name: step for step in self.steps}
        indegree: dict[str, int] = {}
        dependents: dict[str, list[str]] = {name: [] for name in steps_by_name}
        for step in self.steps:
            deps = [dep for dep in step.depends_on if dep in steps_by_name]
            indegree[step.skill_name] = len(deps)
            for dep in deps:
                dependents[dep].append(step.skill_name)

        current = [name for name, degree in indegree.items() if degree == 0]
        layers: list[list[SkillStep]] = []
        visited = 0
        while current:
            layers.append([steps_by_name[name] for name in current])
            visited += len(current)
            next_layer: list[str] = []
            for name in current:
                for child in dependents[name]:
                    indegree[child] -= 1
                    if indegree[child] == 0:
                        next_layer.append(child)
            current = next_layer
        if visited != len(steps_by_name):
            raise ValueError("技能依赖图存在环，无法完成拓扑排序")
        return layers


class SkillOrchestrator:
    """技能编排器，基于注入的执行回调运行技能链或技能依赖图"""

    def __init__(self, registry: SkillRegistry, executor: SkillExecutor):
        self._registry = registry
        self._executor = executor

    async def run_chain(
        self, chain: SkillChain, context: dict[str, Any]
    ) -> list[SkillExecutionResult]:
        """顺序执行技能链，上一步输出写入 context["results"][skill_name]"""
        context.setdefault("results", {})
        results: list[SkillExecutionResult] = []
        aborted = False
        for step in chain.steps:
            if aborted:
                results.append(
                    SkillExecutionResult(
                        skill_name=step.skill_name,
                        success=False,
                        error="链式执行已中止，未执行",
                    )
                )
                continue
            result = await self._execute_step(step, context)
            results.append(result)
            if not result.success and not step.skip_on_failure:
                aborted = True
                logger.warning("技能链执行中止", skill_name=step.skill_name, error=result.error)
        return results

    async def run_dag(
        self, dag: SkillDAG, context: dict[str, Any]
    ) -> list[SkillExecutionResult]:
        """按拓扑分层执行依赖图，同层无依赖节点并行执行"""
        context.setdefault("results", {})
        layers = dag.topological_layers()
        results: list[SkillExecutionResult] = []
        blocked: set[str] = set()
        for layer in layers:
            pending: list[SkillStep] = []
            for step in layer:
                failed_deps = [dep for dep in step.depends_on if dep in blocked]
                if failed_deps:
                    blocked.add(step.skill_name)
                    results.append(
                        SkillExecutionResult(
                            skill_name=step.skill_name,
                            success=False,
                            error=f"上游技能失败: {', '.join(failed_deps)}",
                        )
                    )
                else:
                    pending.append(step)
            if not pending:
                continue
            layer_results = await asyncio.gather(
                *(self._execute_step(step, context) for step in pending)
            )
            for step, result in zip(pending, layer_results):
                results.append(result)
                if not result.success and not step.skip_on_failure:
                    blocked.add(step.skill_name)
                    logger.warning(
                        "技能节点失败，下游依赖将被标记失败",
                        skill_name=step.skill_name,
                        error=result.error,
                    )
        return results

    async def _execute_step(
        self, step: SkillStep, context: dict[str, Any]
    ) -> SkillExecutionResult:
        """执行单个技能步骤，失败按 retry 重试"""
        start = time.perf_counter()
        skill = self._registry.get(step.skill_name)
        if skill is None:
            logger.warning("技能未注册，无法执行", skill_name=step.skill_name)
            return SkillExecutionResult(
                skill_name=step.skill_name,
                success=False,
                error=f"技能未注册: {step.skill_name}",
                duration_ms=(time.perf_counter() - start) * 1000,
            )

        attempts = 0
        last_error: str | None = None
        while attempts <= step.retry:
            attempts += 1
            try:
                output = await self._executor(skill, context)
                context["results"][step.skill_name] = output
                logger.info("技能执行成功", skill_name=step.skill_name, attempts=attempts)
                return SkillExecutionResult(
                    skill_name=step.skill_name,
                    success=True,
                    output=output,
                    duration_ms=(time.perf_counter() - start) * 1000,
                    attempts=attempts,
                )
            except Exception as exc:
                last_error = str(exc)
                logger.warning(
                    "技能执行失败",
                    skill_name=step.skill_name,
                    attempts=attempts,
                    error=last_error,
                )
        return SkillExecutionResult(
            skill_name=step.skill_name,
            success=False,
            error=last_error,
            duration_ms=(time.perf_counter() - start) * 1000,
            attempts=attempts,
        )
