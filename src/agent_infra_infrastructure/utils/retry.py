"""通用异步重试工具（O6 全局重试/降级能力）。

提供 `async_retry` 装饰器，用于为易失败的 IO 操作（记忆存储、沙箱命令、
远程调用等）增加指数退避重试与最终降级（fallback）。不依赖第三方库，
兼容 asyncio 协程函数。
"""

from __future__ import annotations

import asyncio
import functools
import random
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

import structlog

logger = structlog.get_logger(__name__)

T = TypeVar("T")

# 默认不进行重试的异常类型（这些异常通常表示不可恢复的业务错误）
_DEFAULT_NON_RETRYABLE = (ValueError, TypeError, KeyError, AttributeError)


def async_retry(
    max_attempts: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 10.0,
    exponential: float = 2.0,
    jitter: bool = True,
    retry_on: tuple[type[BaseException], ...] | None = None,
    non_retryable: tuple[type[BaseException], ...] = _DEFAULT_NON_RETRYABLE,
    fallback: Callable[[], Awaitable[T]] | None = None,
) -> Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]:
    """为异步函数增加指数退避重试。

    Args:
        max_attempts: 最大尝试次数（含首次），<=1 表示不重试。
        base_delay: 基础退避秒数。
        max_delay: 单次退避上限秒数。
        exponential: 退避增长基数（指数退避）。
        jitter: 是否加入随机抖动，避免惊群。
        retry_on: 仅当异常属于这些类型时才重试；为 None 时重试所有异常
            （除 non_retryable 指定的不可恢复异常外）。
        non_retryable: 命中这些异常类型时直接抛出，不重试。
        fallback: 全部重试失败后的降级回调（异步），返回降级结果；
            为 None 时抛出最后一次异常。
    """

    def decorator(func: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> T:
            if max_attempts <= 1:
                return await func(*args, **kwargs)

            last_exc: BaseException | None = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except non_retryable as e:
                    # 不可恢复异常：直接抛出，不重试
                    logger.warning(
                        "重试跳过不可恢复异常",
                        func=func.__name__,
                        error=str(e),
                    )
                    raise
                except Exception as e:  # noqa: BLE001
                    if retry_on is not None and not isinstance(e, retry_on):
                        raise
                    last_exc = e
                    if attempt >= max_attempts:
                        break
                    delay = min(base_delay * (exponential ** (attempt - 1)), max_delay)
                    if jitter:
                        delay = delay * (0.5 + random.random())
                    logger.warning(
                        "异步操作重试",
                        func=func.__name__,
                        attempt=attempt,
                        max_attempts=max_attempts,
                        delay=round(delay, 3),
                        error=str(e),
                    )
                    await asyncio.sleep(delay)

            if fallback is not None:
                logger.warning(
                    "重试耗尽，执行降级回调",
                    func=func.__name__,
                    error=str(last_exc),
                )
                return await fallback()
            assert last_exc is not None
            raise last_exc

        return wrapper

    return decorator
