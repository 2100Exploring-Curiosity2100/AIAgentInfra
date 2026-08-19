"""内置评测器集合

提供精确匹配、关键词、延迟、成本与 LLM 裁判五类评测器。
"""

from collections.abc import Awaitable, Callable
from typing import Any

import structlog

from agent_infra_capability.observability import CostTracker

from .base import BaseEvaluator, EvalResult

logger = structlog.get_logger(__name__)


class ExactMatchEvaluator(BaseEvaluator):
    """精确匹配评测器：输出与参考答案完全一致则通过"""

    def __init__(self, case_sensitive: bool = True) -> None:
        self._case_sensitive = case_sensitive

    async def evaluate(
        self, input: Any, output: Any, reference: Any | None = None
    ) -> EvalResult:
        """比较输出与参考答案是否完全一致"""
        out_str = str(output)
        ref_str = str(reference)
        if not self._case_sensitive:
            out_str = out_str.lower()
            ref_str = ref_str.lower()
        matched = out_str == ref_str
        return EvalResult(
            score=1.0 if matched else 0.0,
            passed=matched,
            details={"evaluator": "exact_match", "matched": matched},
        )


class KeywordEvaluator(BaseEvaluator):
    """关键词评测器：按输出中命中的关键词比例打分"""

    def __init__(self, keywords: list[str], require_all: bool = True) -> None:
        self._keywords = keywords
        self._require_all = require_all

    async def evaluate(
        self, input: Any, output: Any, reference: Any | None = None
    ) -> EvalResult:
        """统计输出中命中的关键词比例"""
        text = str(output)
        hits = [kw for kw in self._keywords if kw in text]
        score = len(hits) / len(self._keywords) if self._keywords else 1.0
        passed = score >= 1.0 if self._require_all else len(hits) > 0
        return EvalResult(
            score=score,
            passed=passed,
            details={"evaluator": "keyword", "hits": hits, "total": len(self._keywords)},
        )


class LatencyEvaluator(BaseEvaluator):
    """延迟评测器：输出为延迟毫秒数，低于阈值则通过"""

    def __init__(self, max_latency_ms: float) -> None:
        self._max_latency_ms = max_latency_ms

    async def evaluate(
        self, input: Any, output: Any, reference: Any | None = None
    ) -> EvalResult:
        """评估延迟是否在阈值内，超出时按阈值/实际比例给分"""
        latency_ms = float(output)
        passed = latency_ms <= self._max_latency_ms
        if passed:
            score = 1.0
        elif latency_ms > 0:
            score = max(0.0, self._max_latency_ms / latency_ms)
        else:
            score = 0.0
        return EvalResult(
            score=score,
            passed=passed,
            details={
                "evaluator": "latency",
                "latency_ms": latency_ms,
                "max_latency_ms": self._max_latency_ms,
            },
        )


class CostEvaluator(BaseEvaluator):
    """成本评测器：联动 CostTracker，累计成本低于预算则通过"""

    def __init__(
        self,
        cost_tracker: CostTracker,
        max_cost: float,
        session_id: str | None = None,
    ) -> None:
        self._cost_tracker = cost_tracker
        self._max_cost = max_cost
        self._session_id = session_id

    async def evaluate(
        self, input: Any, output: Any, reference: Any | None = None
    ) -> EvalResult:
        """从 CostTracker 读取成本（指定会话或总成本）并与预算比较"""
        if self._session_id is not None:
            cost = self._cost_tracker.get_cost(self._session_id)
        else:
            cost = self._cost_tracker.get_total()
        passed = cost <= self._max_cost
        if passed:
            score = 1.0
        elif cost > 0:
            score = max(0.0, self._max_cost / cost)
        else:
            score = 0.0
        return EvalResult(
            score=score,
            passed=passed,
            details={
                "evaluator": "cost",
                "cost": cost,
                "max_cost": self._max_cost,
                "session_id": self._session_id,
            },
        )


class LLMJudgeEvaluator(BaseEvaluator):
    """LLM 裁判评测器

    构造时接受可选的 LLM 调用回调（接收评测提示词，返回 0.0-1.0 分数）。
    未提供回调时 evaluate 返回带 skipped 标注的结果而非报错。
    """

    def __init__(
        self,
        llm_callback: Callable[[str], Awaitable[float]] | None = None,
        pass_threshold: float = 0.7,
    ) -> None:
        self._llm_callback = llm_callback
        self._pass_threshold = pass_threshold

    async def evaluate(
        self, input: Any, output: Any, reference: Any | None = None
    ) -> EvalResult:
        """构造裁判提示词并调用 LLM 回调打分；无回调时返回 skipped 结果"""
        if self._llm_callback is None:
            logger.info("LLM裁判未配置回调，跳过评测")
            return EvalResult(
                score=0.0,
                passed=False,
                details={"evaluator": "llm_judge", "skipped": True, "reason": "未配置LLM回调"},
            )
        prompt = (
            f"请评估以下回答的质量，给出0.0到1.0的分数。\n"
            f"问题: {input}\n"
            f"回答: {output}\n"
            f"参考答案: {reference if reference is not None else '无'}\n"
        )
        score = float(await self._llm_callback(prompt))
        score = max(0.0, min(1.0, score))
        return EvalResult(
            score=score,
            passed=score >= self._pass_threshold,
            details={
                "evaluator": "llm_judge",
                "skipped": False,
                "pass_threshold": self._pass_threshold,
            },
        )
