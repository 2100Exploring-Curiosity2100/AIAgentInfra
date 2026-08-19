"""评测体系测试

覆盖：各内置评测器单测、LLMJudge 无回调 skipped 路径、EvalRunner 并发运行与
报告聚合、EvalDataset JSON/JSONL 加载。
"""

import asyncio
import json
from typing import Any

import pytest

from agent_infra_capability.eval import (
    CostEvaluator,
    EvalCase,
    EvalDataset,
    EvalResult,
    EvalRunner,
    ExactMatchEvaluator,
    KeywordEvaluator,
    LatencyEvaluator,
    LLMJudgeEvaluator,
)
from agent_infra_capability.observability import CostTracker


class TestExactMatchEvaluator:
    """精确匹配评测器测试"""

    @pytest.mark.asyncio
    async def test_match(self):
        evaluator = ExactMatchEvaluator()
        result = await evaluator.evaluate("问题", "答案", reference="答案")
        assert result.passed
        assert result.score == 1.0

    @pytest.mark.asyncio
    async def test_mismatch(self):
        evaluator = ExactMatchEvaluator()
        result = await evaluator.evaluate("问题", "答案A", reference="答案B")
        assert not result.passed
        assert result.score == 0.0

    @pytest.mark.asyncio
    async def test_case_insensitive(self):
        evaluator = ExactMatchEvaluator(case_sensitive=False)
        result = await evaluator.evaluate("q", "Hello", reference="hello")
        assert result.passed


class TestKeywordEvaluator:
    """关键词评测器测试"""

    @pytest.mark.asyncio
    async def test_all_keywords_hit(self):
        evaluator = KeywordEvaluator(keywords=["苹果", "香蕉"])
        result = await evaluator.evaluate("q", "苹果和香蕉都是水果")
        assert result.passed
        assert result.score == 1.0

    @pytest.mark.asyncio
    async def test_partial_hit_require_all(self):
        evaluator = KeywordEvaluator(keywords=["苹果", "香蕉"], require_all=True)
        result = await evaluator.evaluate("q", "只有苹果")
        assert not result.passed
        assert result.score == 0.5

    @pytest.mark.asyncio
    async def test_partial_hit_require_any(self):
        evaluator = KeywordEvaluator(keywords=["苹果", "香蕉"], require_all=False)
        result = await evaluator.evaluate("q", "只有苹果")
        assert result.passed
        assert result.details["hits"] == ["苹果"]


class TestLatencyEvaluator:
    """延迟评测器测试"""

    @pytest.mark.asyncio
    async def test_within_threshold(self):
        evaluator = LatencyEvaluator(max_latency_ms=100.0)
        result = await evaluator.evaluate("q", 50.0)
        assert result.passed
        assert result.score == 1.0

    @pytest.mark.asyncio
    async def test_exceeds_threshold(self):
        evaluator = LatencyEvaluator(max_latency_ms=100.0)
        result = await evaluator.evaluate("q", 200.0)
        assert not result.passed
        assert result.score == 0.5


class TestCostEvaluator:
    """成本评测器测试（联动 CostTracker）"""

    @pytest.mark.asyncio
    async def test_within_budget(self):
        tracker = CostTracker()
        tracker.record("gpt-4o-mini", input_tokens=1000, output_tokens=1000)
        evaluator = CostEvaluator(cost_tracker=tracker, max_cost=1.0)
        result = await evaluator.evaluate("q", "out")
        assert result.passed
        assert result.details["cost"] == pytest.approx(0.00075)

    @pytest.mark.asyncio
    async def test_exceeds_budget(self):
        tracker = CostTracker()
        tracker.record("claude-opus-4", input_tokens=100000, output_tokens=100000)
        evaluator = CostEvaluator(cost_tracker=tracker, max_cost=0.001)
        result = await evaluator.evaluate("q", "out")
        assert not result.passed

    @pytest.mark.asyncio
    async def test_session_scoped_cost(self):
        tracker = CostTracker()
        tracker.record("gpt-4o", 1000, 1000, session_id="s1")
        tracker.record("claude-opus-4", 100000, 100000, session_id="s2")
        evaluator = CostEvaluator(cost_tracker=tracker, max_cost=0.1, session_id="s1")
        result = await evaluator.evaluate("q", "out")
        assert result.passed


class TestLLMJudgeEvaluator:
    """LLM 裁判评测器测试"""

    @pytest.mark.asyncio
    async def test_no_callback_skipped(self):
        evaluator = LLMJudgeEvaluator()
        result = await evaluator.evaluate("问题", "回答", reference="参考")
        assert not result.passed
        assert result.score == 0.0
        assert result.details["skipped"] is True

    @pytest.mark.asyncio
    async def test_with_callback(self):
        prompts: list[str] = []

        async def judge(prompt: str) -> float:
            prompts.append(prompt)
            return 0.9

        evaluator = LLMJudgeEvaluator(llm_callback=judge, pass_threshold=0.7)
        result = await evaluator.evaluate("问题", "回答", reference="参考")
        assert result.passed
        assert result.score == 0.9
        assert result.details["skipped"] is False
        assert "问题" in prompts[0]

    @pytest.mark.asyncio
    async def test_callback_below_threshold(self):
        async def judge(prompt: str) -> float:
            return 0.3

        evaluator = LLMJudgeEvaluator(llm_callback=judge, pass_threshold=0.7)
        result = await evaluator.evaluate("q", "out")
        assert not result.passed


class TestEvalDataset:
    """评测数据集测试"""

    def test_from_list(self):
        dataset = EvalDataset.from_list(
            [
                {"input": "1+1", "expected": "2"},
                EvalCase(input="2+2", expected="4"),
            ]
        )
        assert len(dataset) == 2
        assert all(isinstance(case, EvalCase) for case in dataset)

    def test_from_jsonl(self, tmp_path):
        file_path = tmp_path / "cases.jsonl"
        lines = [
            json.dumps({"id": "c1", "input": "你好", "expected": "hello"}, ensure_ascii=False),
            "",
            json.dumps({"id": "c2", "input": "再见", "expected": "bye"}, ensure_ascii=False),
        ]
        file_path.write_text("\n".join(lines), encoding="utf-8")

        dataset = EvalDataset.from_jsonl(file_path)
        assert len(dataset) == 2
        assert dataset.cases[0].id == "c1"
        assert dataset.cases[1].expected == "bye"
        assert dataset.name == "cases"

    def test_from_json(self, tmp_path):
        file_path = tmp_path / "cases.json"
        file_path.write_text(
            json.dumps([{"input": "a", "expected": "b"}]), encoding="utf-8"
        )
        dataset = EvalDataset.load(file_path)
        assert len(dataset) == 1

    def test_from_jsonl_invalid_line(self, tmp_path):
        file_path = tmp_path / "bad.jsonl"
        file_path.write_text('["不是对象"]', encoding="utf-8")
        with pytest.raises(ValueError):
            EvalDataset.from_jsonl(file_path)

    def test_case_reference_alias(self):
        case = EvalCase(input="q", expected="a")
        assert case.reference == "a"


class TestEvalRunner:
    """评测运行器测试"""

    @pytest.mark.asyncio
    async def test_run_and_aggregate(self):
        dataset = EvalDataset.from_list(
            [
                {"input": "a", "expected": "A"},
                {"input": "b", "expected": "B"},
                {"input": "c", "expected": "X"},
            ]
        )

        async def task_fn(input_data: Any) -> str:
            return str(input_data).upper()

        runner = EvalRunner(evaluator=ExactMatchEvaluator(), max_concurrency=2)
        report = await runner.run(dataset, task_fn)

        assert report.total_cases == 3
        assert report.passed_cases == 2
        assert report.pass_rate == pytest.approx(2 / 3)
        assert report.avg_score == pytest.approx(2 / 3)
        assert report.p95_latency_ms >= 0.0
        assert len(report.case_results) == 3

    @pytest.mark.asyncio
    async def test_run_concurrency_limited(self):
        dataset = EvalDataset.from_list(
            [{"input": i, "expected": str(i)} for i in range(6)]
        )
        current = 0
        peak = 0

        async def task_fn(input_data: Any) -> str:
            nonlocal current, peak
            current += 1
            peak = max(peak, current)
            await asyncio.sleep(0.01)
            current -= 1
            return str(input_data)

        runner = EvalRunner(evaluator=ExactMatchEvaluator(), max_concurrency=2)
        report = await runner.run(dataset, task_fn)
        assert report.passed_cases == 6
        assert peak <= 2

    @pytest.mark.asyncio
    async def test_task_error_recorded(self):
        dataset = EvalDataset.from_list([{"input": "boom", "expected": "x"}])

        async def task_fn(input_data: Any) -> str:
            raise RuntimeError("执行失败")

        runner = EvalRunner(evaluator=ExactMatchEvaluator())
        report = await runner.run(dataset, task_fn)
        assert report.passed_cases == 0
        assert report.case_results[0].error == "执行失败"

    @pytest.mark.asyncio
    async def test_push_scores_to_tracing_backend(self):
        events: list[tuple[str, dict[str, Any] | None]] = []

        class FakeBackend:
            async def start_trace(
                self, name: str, metadata: dict[str, Any] | None = None
            ) -> str:
                return "trace-1"

            async def end_trace(self, trace_id: str, result: Any | None = None) -> None:
                events.append(("end", result))

            async def log_event(
                self, trace_id: str, event: str, data: dict[str, Any] | None = None
            ) -> None:
                events.append((event, data))

        dataset = EvalDataset.from_list([{"input": "a", "expected": "a"}])

        async def task_fn(input_data: Any) -> str:
            return str(input_data)

        runner = EvalRunner(
            evaluator=ExactMatchEvaluator(), tracing_backend=FakeBackend()
        )
        report = await runner.run(dataset, task_fn)
        assert report.pass_rate == 1.0
        score_events = [e for e in events if e[0] == "eval_score"]
        assert len(score_events) == 1
        assert score_events[0][1]["score"] == 1.0

    @pytest.mark.asyncio
    async def test_total_cost_from_tracker(self):
        tracker = CostTracker()
        dataset = EvalDataset.from_list([{"input": "a", "expected": "a"}])

        async def task_fn(input_data: Any) -> str:
            tracker.record("gpt-4o", input_tokens=1000, output_tokens=1000)
            return str(input_data)

        runner = EvalRunner(evaluator=ExactMatchEvaluator(), cost_tracker=tracker)
        report = await runner.run(dataset, task_fn)
        assert report.total_cost == pytest.approx(0.0125)


class TestEvalResultModel:
    """评测结果模型默认值测试"""

    def test_defaults(self):
        result = EvalResult()
        assert result.score == 0.0
        assert result.passed is False
        assert result.details == {}
