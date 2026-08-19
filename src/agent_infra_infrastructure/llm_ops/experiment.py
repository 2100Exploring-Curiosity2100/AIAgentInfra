"""A/B 实验追踪器

提供实验变体定义、一致性哈希稳定分桶与指标记录/均值聚合。
纯内存实现，无外部依赖。
"""

import hashlib

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class ExperimentVariant(BaseModel):
    """实验变体"""

    name: str = Field(description="变体名称")
    weight: float = Field(description="流量权重（0-1）")


class ExperimentTracker:
    """实验追踪器，支持稳定分桶与指标聚合"""

    def __init__(self) -> None:
        self._experiments: dict[str, list[ExperimentVariant]] = {}
        self._metrics: dict[str, dict[str, dict[str, list[float]]]] = {}

    def create_experiment(self, experiment_id: str, variants: list[ExperimentVariant]) -> None:
        """创建实验，变体权重和须为 1±0.01"""
        if not variants:
            raise ValueError("实验变体列表不能为空")
        total = sum(v.weight for v in variants)
        if abs(total - 1.0) > 0.01:
            raise ValueError(f"实验 {experiment_id} 变体权重和必须为1，当前为 {total}")
        self._experiments[experiment_id] = list(variants)
        self._metrics[experiment_id] = {}
        logger.info("已创建实验", experiment_id=experiment_id, variants=len(variants))

    def assign(self, experiment_id: str, user_id: str) -> str:
        """按一致性哈希将用户稳定分配到某个变体"""
        variants = self._experiments.get(experiment_id)
        if not variants:
            raise ValueError(f"实验不存在: {experiment_id}")
        digest = hashlib.md5(f"{experiment_id}:{user_id}".encode()).hexdigest()
        bucket = int(digest, 16) / float(1 << 128)
        cumulative = 0.0
        for variant in variants:
            cumulative += variant.weight
            if bucket < cumulative:
                return variant.name
        return variants[-1].name

    def record_metric(
        self, experiment_id: str, variant: str, metric_name: str, value: float
    ) -> None:
        """记录指定变体的一次指标值"""
        if experiment_id not in self._experiments:
            raise ValueError(f"实验不存在: {experiment_id}")
        variant_metrics = self._metrics[experiment_id].setdefault(variant, {})
        variant_metrics.setdefault(metric_name, []).append(value)

    def get_results(self, experiment_id: str) -> dict[str, dict[str, float]]:
        """返回实验结果：变体 → 指标 → 均值"""
        results: dict[str, dict[str, float]] = {}
        for variant, metrics in self._metrics.get(experiment_id, {}).items():
            results[variant] = {
                metric_name: sum(values) / len(values)
                for metric_name, values in metrics.items()
                if values
            }
        return results
