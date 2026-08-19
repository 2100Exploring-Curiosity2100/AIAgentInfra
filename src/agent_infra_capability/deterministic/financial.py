"""金融级确定性校验模块

提供金额值对象（内部 Decimal，拒绝 float）与金融校验器（金额区间校验、
幂等重复请求检查）。金融零差错红线：金额一律 Decimal，禁止 float。
"""

from collections import OrderedDict
from decimal import Decimal, InvalidOperation
from typing import Any

import structlog
from pydantic import BaseModel, Field, field_validator

logger = structlog.get_logger(__name__)

DEFAULT_MAX_TRACKED_IDS = 10000


class MoneyAmount(BaseModel):
    """金额值对象

    内部使用 Decimal 存储，拒绝 float 传入（str/int/Decimal 可），
    精度不超过 2 位小数，且不允许负数。
    """

    amount: Decimal = Field(description="金额（Decimal，禁止 float）")
    currency: str = Field(default="CNY", description="币种代码（ISO 4217）")

    @field_validator("amount", mode="before")
    @classmethod
    def _coerce_amount(cls, v: Any) -> Decimal:
        """拒绝 float，仅接受 str/int/Decimal"""
        if isinstance(v, float):
            raise ValueError("金额禁止使用 float（存在精度丢失风险），请使用 str/int/Decimal")
        if isinstance(v, Decimal):
            return v
        if isinstance(v, (int, str)):
            try:
                return Decimal(str(v))
            except InvalidOperation as e:
                raise ValueError(f"金额格式非法: {v!r}") from e
        raise ValueError(f"不支持的金额类型: {type(v).__name__}")

    @field_validator("amount")
    @classmethod
    def _validate_amount(cls, v: Decimal) -> Decimal:
        """校验金额有限、非负、精度不超过 2 位小数"""
        if not v.is_finite():
            raise ValueError("金额必须是有限数值")
        if v < 0:
            raise ValueError("金额不允许为负数")
        exponent = v.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -2:
            raise ValueError("金额精度不得超过 2 位小数")
        return v


class FinancialValidator:
    """金融校验器

    提供金额区间校验与基于 correlation_id 的幂等检查
    （同 correlation_id 的重复请求将被拒绝，基于内存集合）。

    已记录的 correlation_id 有容量上限（max_tracked），超限后按 FIFO 淘汰
    最早的 id，避免长期运行时内存无上限增长（被淘汰的 id 失去幂等保护）。
    """

    def __init__(
        self,
        min_amount: Decimal = Decimal("0.01"),
        max_amount: Decimal = Decimal("1000000"),
        max_tracked: int = DEFAULT_MAX_TRACKED_IDS,
    ):
        if max_tracked < 1:
            raise ValueError(f"max_tracked 必须大于 0，当前: {max_tracked}")
        self._min_amount = min_amount
        self._max_amount = max_amount
        self._max_tracked = max_tracked
        # OrderedDict 充当有序集合：保留 O(1) 查重，同时支持 FIFO 淘汰
        self._seen_correlation_ids: OrderedDict[str, None] = OrderedDict()
        self._logger = logger.bind(component="FinancialValidator")

    @property
    def max_tracked(self) -> int:
        """幂等记录的容量上限"""
        return self._max_tracked

    def validate_amount_range(self, money: MoneyAmount) -> tuple[bool, str]:
        """校验金额是否落在允许区间内

        Returns:
            (是否通过, 原因说明)
        """
        if money.amount < self._min_amount:
            reason = f"金额 {money.amount} 低于下限 {self._min_amount}"
            self._logger.warning("金额区间校验失败", reason=reason)
            return False, reason
        if money.amount > self._max_amount:
            reason = f"金额 {money.amount} 超过上限 {self._max_amount}"
            self._logger.warning("金额区间校验失败", reason=reason)
            return False, reason
        return True, "金额区间校验通过"

    def check_idempotency(self, correlation_id: str) -> tuple[bool, str]:
        """幂等检查：同 correlation_id 的重复请求拒绝

        Returns:
            (是否为首次请求, 原因说明)
        """
        if correlation_id in self._seen_correlation_ids:
            reason = f"重复请求被拒绝（correlation_id={correlation_id} 已处理）"
            self._logger.warning("幂等检查失败", correlation_id=correlation_id)
            return False, reason
        self._seen_correlation_ids[correlation_id] = None
        while len(self._seen_correlation_ids) > self._max_tracked:
            evicted, _ = self._seen_correlation_ids.popitem(last=False)
            self._logger.warning(
                "幂等记录达到容量上限，淘汰最老的 correlation_id",
                evicted_correlation_id=evicted,
                max_tracked=self._max_tracked,
            )
        return True, "幂等检查通过"

    def reset_idempotency(self) -> None:
        """清空幂等记录（测试或窗口轮换用）"""
        self._seen_correlation_ids.clear()
