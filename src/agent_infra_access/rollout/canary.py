"""金丝雀发布（Canary Release）模块

提供金丝雀分流、指标采集与自动回滚：
- 状态机：PENDING -> RUNNING -> PROMOTED / ROLLED_BACK（非法转换抛 ValueError）
- 一致性哈希分桶分流，仅 RUNNING 状态才按比例分流到 canary；
  PROMOTED 后全量走 canary，PENDING/ROLLED_BACK 全走 stable
- canary 样本达到 min_samples 后按错误率与 P95 延迟自动评估回滚
"""
import hashlib
import math
from enum import Enum
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)

STABLE_VARIANT = "stable"
CANARY_VARIANT = "canary"


class CanaryStatus(str, Enum):
    """金丝雀发布状态枚举"""
    PENDING = "pending"
    RUNNING = "running"
    PROMOTED = "promoted"
    ROLLED_BACK = "rolled_back"


class CanaryConfig(BaseModel):
    """金丝雀发布配置"""
    name: str = Field(..., description="发布名称（唯一标识）")
    canary_percentage: float = Field(
        10.0, ge=0.0, le=100.0, description="金丝雀流量百分比（0-100）"
    )
    max_error_rate: float = Field(0.05, ge=0.0, le=1.0, description="最大可容忍错误率（0-1）")
    max_latency_ms: float = Field(5000.0, gt=0.0, description="最大可容忍 P95 延迟（毫秒）")
    min_samples: int = Field(20, gt=0, description="触发自动评估所需的最小 canary 样本数")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class _VariantMetrics:
    """单个变体的指标累积"""

    def __init__(self) -> None:
        self.total: int = 0
        self.failures: int = 0
        self.latencies_ms: list[float] = []

    def record(self, success: bool, latency_ms: float) -> None:
        self.total += 1
        if not success:
            self.failures += 1
        self.latencies_ms.append(latency_ms)

    @property
    def error_rate(self) -> float:
        if self.total == 0:
            return 0.0
        return self.failures / self.total

    @property
    def p95_latency_ms(self) -> float:
        if not self.latencies_ms:
            return 0.0
        ordered = sorted(self.latencies_ms)
        index = max(0, math.ceil(len(ordered) * 0.95) - 1)
        return ordered[index]


class CanaryController:
    """金丝雀发布控制器"""

    def __init__(self, config: CanaryConfig) -> None:
        self._config = config
        self._status = CanaryStatus.PENDING
        self._metrics: dict[str, _VariantMetrics] = {
            STABLE_VARIANT: _VariantMetrics(),
            CANARY_VARIANT: _VariantMetrics(),
        }

    @property
    def config(self) -> CanaryConfig:
        """发布配置"""
        return self._config

    @property
    def status(self) -> CanaryStatus:
        """当前发布状态"""
        return self._status

    def start(self) -> None:
        """启动金丝雀发布（PENDING -> RUNNING）

        Raises:
            ValueError: 非法状态转换
        """
        if self._status != CanaryStatus.PENDING:
            raise ValueError(f"非法状态转换: {self._status.value} -> running")
        self._status = CanaryStatus.RUNNING
        logger.info("金丝雀发布已启动", canary=self._config.name)

    def route(self, user_id: str | None) -> str:
        """路由分流，返回 "stable" 或 "canary"

        RUNNING 状态按一致性哈希分桶分流保证同一用户结果稳定；
        PROMOTED（已全量发布）后所有流量走 canary；
        PENDING / ROLLED_BACK 状态全部走 stable

        Args:
            user_id: 用户ID

        Returns:
            变体名称（"stable" / "canary"）
        """
        if self._status == CanaryStatus.PROMOTED:
            return CANARY_VARIANT
        if self._status != CanaryStatus.RUNNING:
            return STABLE_VARIANT
        if user_id is None:
            if self._config.canary_percentage >= 100.0:
                return CANARY_VARIANT
            return STABLE_VARIANT
        digest = hashlib.md5(f"{self._config.name}:{user_id}".encode()).hexdigest()
        bucket = int(digest, 16) % 100
        if bucket < self._config.canary_percentage:
            return CANARY_VARIANT
        return STABLE_VARIANT

    def record_result(self, variant: str, success: bool, latency_ms: float) -> None:
        """记录单次调用结果

        Args:
            variant: 变体名称（"stable" / "canary"）
            success: 是否成功
            latency_ms: 延迟（毫秒）

        Raises:
            ValueError: 未知变体
        """
        if variant not in self._metrics:
            raise ValueError(f"未知变体: {variant}")
        self._metrics[variant].record(success, latency_ms)

    def evaluate(self) -> CanaryStatus:
        """评估金丝雀健康状况

        canary 样本达到 min_samples 后：错误率或 P95 延迟超阈值 -> 自动 ROLLED_BACK；
        健康则保持 RUNNING。非 RUNNING 状态直接返回当前状态。

        Returns:
            评估后的发布状态
        """
        if self._status != CanaryStatus.RUNNING:
            return self._status

        canary = self._metrics[CANARY_VARIANT]
        if canary.total < self._config.min_samples:
            return self._status

        if canary.error_rate > self._config.max_error_rate:
            logger.warning(
                "金丝雀错误率超阈值，自动回滚",
                canary=self._config.name,
                error_rate=canary.error_rate,
                max_error_rate=self._config.max_error_rate,
            )
            self._status = CanaryStatus.ROLLED_BACK
            return self._status

        if canary.p95_latency_ms > self._config.max_latency_ms:
            logger.warning(
                "金丝雀P95延迟超阈值，自动回滚",
                canary=self._config.name,
                p95_latency_ms=canary.p95_latency_ms,
                max_latency_ms=self._config.max_latency_ms,
            )
            self._status = CanaryStatus.ROLLED_BACK
            return self._status

        return self._status

    def promote(self) -> None:
        """全量发布（RUNNING -> PROMOTED）

        Raises:
            ValueError: 非法状态转换
        """
        if self._status != CanaryStatus.RUNNING:
            raise ValueError(f"非法状态转换: {self._status.value} -> promoted")
        self._status = CanaryStatus.PROMOTED
        logger.info("金丝雀发布已全量", canary=self._config.name)

    def rollback(self) -> None:
        """手动回滚（RUNNING -> ROLLED_BACK）

        Raises:
            ValueError: 非法状态转换
        """
        if self._status != CanaryStatus.RUNNING:
            raise ValueError(f"非法状态转换: {self._status.value} -> rolled_back")
        self._status = CanaryStatus.ROLLED_BACK
        logger.info("金丝雀发布已回滚", canary=self._config.name)

    def get_metrics_summary(self) -> dict[str, dict[str, float]]:
        """获取各变体指标摘要

        Returns:
            变体名称到指标（样本数/错误率/P95延迟）的映射
        """
        return {
            variant: {
                "total": float(metrics.total),
                "error_rate": metrics.error_rate,
                "p95_latency_ms": metrics.p95_latency_ms,
            }
            for variant, metrics in self._metrics.items()
        }
