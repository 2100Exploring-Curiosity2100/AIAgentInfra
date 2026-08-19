"""评测体系基础模块

提供评测器抽象基类（BaseEvaluator）与评测数据模型（EvalResult、EvalCase、
EvalCaseResult、EvalReport）。
"""

from abc import ABC, abstractmethod
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class EvalResult(BaseModel):
    """单次评测结果模型"""

    score: float = Field(default=0.0, description="评测分数（0.0-1.0）")
    passed: bool = Field(default=False, description="是否通过评测")
    details: dict[str, Any] = Field(default_factory=dict, description="评测详情")


class EvalCase(BaseModel):
    """评测用例模型"""

    id: str = Field(default_factory=lambda: str(uuid4()), description="用例唯一标识")
    input: Any = Field(default=None, description="用例输入")
    expected: Any = Field(default=None, description="期望输出/参考答案")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")

    @property
    def reference(self) -> Any:
        """参考答案（expected 的别名）"""
        return self.expected


class EvalCaseResult(BaseModel):
    """单个用例的运行与评测结果"""

    case_id: str = Field(description="用例唯一标识")
    result: EvalResult = Field(description="评测结果")
    output: Any = Field(default=None, description="被评测系统的实际输出")
    latency_ms: float = Field(default=0.0, description="执行延迟（毫秒）")
    error: str | None = Field(default=None, description="执行错误信息")


class EvalReport(BaseModel):
    """评测报告模型"""

    total_cases: int = Field(default=0, description="用例总数")
    passed_cases: int = Field(default=0, description="通过用例数")
    pass_rate: float = Field(default=0.0, description="通过率（0.0-1.0）")
    avg_score: float = Field(default=0.0, description="平均分数")
    p95_latency_ms: float = Field(default=0.0, description="P95 延迟（毫秒）")
    total_cost: float = Field(default=0.0, description="总成本")
    case_results: list[EvalCaseResult] = Field(default_factory=list, description="各用例结果")


class BaseEvaluator(ABC):
    """评测器抽象基类"""

    @abstractmethod
    async def evaluate(
        self, input: Any, output: Any, reference: Any | None = None
    ) -> EvalResult:
        """对单个输入/输出进行评测，返回评测结果"""
        ...
