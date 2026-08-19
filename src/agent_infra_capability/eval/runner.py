"""评测运行器

提供 EvalRunner：批量并发运行评测数据集（asyncio.gather + Semaphore 限并发），
聚合 EvalReport，并可选将分数推送到 TracingBackend。
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

import structlog

from agent_infra_capability.observability import CostTracker, TracingBackend

from .base import BaseEvaluator, EvalCase, EvalCaseResult, EvalReport, EvalResult
from .dataset import EvalDataset

logger = structlog.get_logger(__name__)


def _percentile(values: list[float], percentile: float) -> float:
    """计算给定分位数（最近秩法）"""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round(percentile / 100.0 * len(ordered))) - 1))
    return ordered[index]


class EvalRunner:
    """评测运行器，批量运行数据集并聚合报告"""

    def __init__(
        self,
        evaluator: BaseEvaluator,
        max_concurrency: int = 5,
        tracing_backend: TracingBackend | None = None,
        cost_tracker: CostTracker | None = None,
    ) -> None:
        self._evaluator = evaluator
        self._max_concurrency = max_concurrency
        self._tracing_backend = tracing_backend
        self._cost_tracker = cost_tracker
        self._logger = logger.bind(component="EvalRunner")

    async def run(
        self,
        dataset: EvalDataset,
        task_fn: Callable[[Any], Awaitable[Any]],
    ) -> EvalReport:
        """并发运行数据集中全部用例并聚合评测报告

        task_fn 为被评测系统的执行函数（接收用例输入，返回输出）。
        """
        self._logger.info(
            "开始评测", dataset=dataset.name, case_count=len(dataset),
            max_concurrency=self._max_concurrency,
        )
        cost_before = self._cost_tracker.get_total() if self._cost_tracker else 0.0
        semaphore = asyncio.Semaphore(self._max_concurrency)

        async def _run_case(case: EvalCase) -> EvalCaseResult:
            async with semaphore:
                return await self._execute_case(case, task_fn)

        case_results = list(
            await asyncio.gather(*[_run_case(case) for case in dataset.cases])
        )
        cost_after = self._cost_tracker.get_total() if self._cost_tracker else 0.0
        report = self._aggregate(case_results, total_cost=cost_after - cost_before)
        await self._push_scores(dataset, report)
        self._logger.info(
            "评测完成",
            dataset=dataset.name,
            pass_rate=report.pass_rate,
            avg_score=report.avg_score,
        )
        return report

    async def _execute_case(
        self,
        case: EvalCase,
        task_fn: Callable[[Any], Awaitable[Any]],
    ) -> EvalCaseResult:
        """运行单个用例：执行任务、计时、评测"""
        start = time.perf_counter()
        try:
            output = await task_fn(case.input)
        except Exception as e:
            latency_ms = (time.perf_counter() - start) * 1000.0
            self._logger.warning("用例执行失败", case_id=case.id, error=str(e))
            return EvalCaseResult(
                case_id=case.id,
                result=EvalResult(score=0.0, passed=False, details={"error": str(e)}),
                latency_ms=latency_ms,
                error=str(e),
            )
        latency_ms = (time.perf_counter() - start) * 1000.0
        result = await self._evaluator.evaluate(case.input, output, case.expected)
        return EvalCaseResult(
            case_id=case.id,
            result=result,
            output=output,
            latency_ms=latency_ms,
        )

    def _aggregate(
        self, case_results: list[EvalCaseResult], total_cost: float
    ) -> EvalReport:
        """聚合各用例结果为评测报告"""
        total = len(case_results)
        passed = sum(1 for r in case_results if r.result.passed)
        scores = [r.result.score for r in case_results]
        latencies = [r.latency_ms for r in case_results]
        return EvalReport(
            total_cases=total,
            passed_cases=passed,
            pass_rate=passed / total if total else 0.0,
            avg_score=sum(scores) / total if total else 0.0,
            p95_latency_ms=_percentile(latencies, 95.0),
            total_cost=total_cost,
            case_results=case_results,
        )

    async def _push_scores(self, dataset: EvalDataset, report: EvalReport) -> None:
        """将评测分数推送到 TracingBackend（未配置时跳过）"""
        if self._tracing_backend is None:
            return
        trace_id = await self._tracing_backend.start_trace(
            f"eval:{dataset.name}",
            metadata={"case_count": report.total_cases},
        )
        for case_result in report.case_results:
            await self._tracing_backend.log_event(
                trace_id,
                "eval_score",
                data={
                    "case_id": case_result.case_id,
                    "score": case_result.result.score,
                    "passed": case_result.result.passed,
                    "latency_ms": case_result.latency_ms,
                },
            )
        await self._tracing_backend.end_trace(
            trace_id,
            result={
                "pass_rate": report.pass_rate,
                "avg_score": report.avg_score,
                "p95_latency_ms": report.p95_latency_ms,
                "total_cost": report.total_cost,
            },
        )
