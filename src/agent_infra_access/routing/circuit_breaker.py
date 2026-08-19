"""下游调用韧性：超时 + 熔断

- `CircuitBreaker`：经典三态熔断器（CLOSED/OPEN/HALF_OPEN），基于连续失败计数，
  达到阈值后进入 OPEN 并拒绝请求，经过恢复窗口后进入 HALF_OPEN 试探。
- `ResilientDownstream`：对 `DownstreamService.process_message` 包装
  超时（asyncio.wait_for）与熔断，使单点慢/故障依赖不拖垮整体。
"""
import asyncio
import time
from enum import Enum
from typing import Awaitable

import structlog

from .engine import DownstreamService

logger = structlog.get_logger(__name__)


class CircuitOpenError(Exception):
    """熔断器处于 OPEN 状态时抛出。"""


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """基于失败计数的熔断器（单进程）。

    线程/协程安全通过 asyncio.Lock 保证。
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_seconds: int = 30,
        expected_exceptions: tuple[type[BaseException], ...] = (Exception,),
    ):
        self._failure_threshold = failure_threshold
        self._recovery_seconds = recovery_seconds
        self._expected = expected_exceptions
        self._failures = 0
        self._state = CircuitState.CLOSED
        self._opened_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        return self._state

    async def call(self, coro_factory: "Callable[[], Awaitable]"):
        """执行 coro_factory() 返回的 awaitable；熔断打开时直接抛 CircuitOpenError。

        coro_factory 在允许执行时才被调用，避免被拒绝的请求留下未 await 的协程。
        """
        async with self._lock:
            if self._state == CircuitState.OPEN:
                if time.time() - self._opened_at >= self._recovery_seconds:
                    self._state = CircuitState.HALF_OPEN
                else:
                    raise CircuitOpenError("熔断器处于打开状态，拒绝请求")

        try:
            result = await coro_factory()
        except self._expected:
            async with self._lock:
                self._failures += 1
                if self._failures >= self._failure_threshold:
                    self._state = CircuitState.OPEN
                    self._opened_at = time.time()
                    logger.warning("熔断器打开", failures=self._failures)
            raise

        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.CLOSED
                self._failures = 0
                logger.info("熔断器恢复为关闭")
        return result

    def reset(self) -> None:
        self._failures = 0
        self._state = CircuitState.CLOSED
        self._opened_at = 0.0


class ResilientDownstream(DownstreamService):
    """对下游服务包装超时与熔断。

    - timeout: 单次 process_message 的最长耗时（秒），超时抛 TimeoutError
    - breaker: 可选的 CircuitBreaker 实例
    """

    def __init__(
        self,
        downstream: DownstreamService,
        timeout: float | None = None,
        breaker: CircuitBreaker | None = None,
    ):
        self._downstream = downstream
        self._timeout = timeout
        self._breaker = breaker

    @property
    def wrapped(self) -> DownstreamService:
        return self._downstream

    async def process_message(self, message, agent_id, metadata):
        async def _do():
            return await self._downstream.process_message(message, agent_id, metadata)

        if self._breaker is not None:
            coro = self._breaker.call(_do)
        else:
            coro = _do()

        if self._timeout is not None:
            coro = asyncio.wait_for(coro, self._timeout)

        try:
            return await coro
        except CircuitOpenError:
            logger.warning("下游熔断，请求被拒绝", agent_id=agent_id)
            raise
