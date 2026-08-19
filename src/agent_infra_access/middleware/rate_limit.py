"""限流保护中间件

提供 API 限流保护，防止恶意请求和过载。

- `RateLimiter`：进程内滑动窗口（单副本默认）。
- `RedisRateLimiter`：基于 Redis 有序集合的滑动窗口（多副本共享、原子操作）。
- `RateLimitMiddleware`：按 `request.app.state.settings.RATE_LIMIT_STORE` 在首次请求时
  懒加载后端，无需在应用构建期解析配置。
"""
import time

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = structlog.get_logger(__name__)

# 这些路径不参与限流统计
_SKIP_PATHS = frozenset(["/health", "/health/live", "/health/ready", "/docs", "/openapi.json", "/metrics"])


class RateLimiter:
    """进程内切面窗口限流器（单副本）"""

    def __init__(self, max_requests: int = 100, window_seconds: int = 60):
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._requests: dict[str, list] = {}
        self._logger = logger.bind(component="RateLimiter")

    def is_allowed(self, client_id: str) -> bool:
        now = time.time()
        if client_id not in self._requests:
            self._requests[client_id] = []
        # 清理过期请求
        self._requests[client_id] = [
            t for t in self._requests[client_id]
            if now - t < self._window_seconds
        ]
        if len(self._requests[client_id]) >= self._max_requests:
            self._logger.warning(
                "请求频率超限",
                client_id=client_id,
                current_count=len(self._requests[client_id]),
                max_requests=self._max_requests,
            )
            return False
        self._requests[client_id].append(now)
        return True

    def get_remaining(self, client_id: str) -> int:
        now = time.time()
        if client_id not in self._requests:
            return self._max_requests
        current = [t for t in self._requests[client_id] if now - t < self._window_seconds]
        return max(0, self._max_requests - len(current))

    def reset(self, client_id: str | None = None) -> None:
        if client_id:
            self._requests.pop(client_id, None)
        else:
            self._requests.clear()


class RedisRateLimiter:
    """基于 Redis 有序集合的滑动窗口限流器（多副本共享）

    每个 client_id 对应一个 zset：member=请求时间戳（字符串），score=时间戳。
    通过 ZREMRANGEBYSCORE 清理过期、ZADD 记录、ZCARD 计数，整体近似原子。
    """

    def __init__(self, redis_client, max_requests: int = 100, window_seconds: int = 60):
        self._redis = redis_client
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._logger = logger.bind(component="RedisRateLimiter")

    @staticmethod
    def _key(client_id: str) -> str:
        return f"ratelimit:{client_id}"

    async def is_allowed(self, client_id: str) -> tuple[bool, int]:
        now = time.time()
        key = self._key(client_id)
        member = str(now)
        try:
            async with self._redis.pipeline(transaction=False) as pipe:
                pipe.zremrangebyscore(key, 0, now - self._window_seconds)
                pipe.zadd(key, {member: now})
                pipe.zcard(key)
                pipe.expire(key, self._window_seconds)
                _, _, count, _ = await pipe.execute()
            count = int(count)
            if count > self._max_requests:
                # 拒绝本次请求：回滚刚写入的请求，避免计数被放行请求占用
                await self._redis.zrem(key, member)
                self._logger.warning(
                    "请求频率超限(redis)",
                    client_id=client_id,
                    current_count=count,
                    max_requests=self._max_requests,
                )
                return False, max(0, self._max_requests - count)
            return True, max(0, self._max_requests - count)
        except Exception as exc:  # noqa: BLE001 - Redis 异常时不阻断业务
            self._logger.warning("Redis 限流失败，降级为放行", error=str(exc))
            return True, self._max_requests

    async def get_remaining(self, client_id: str) -> int:
        now = time.time()
        key = self._key(client_id)
        try:
            count = await self._redis.zcount(key, now - self._window_seconds, now)
            return max(0, self._max_requests - int(count))
        except Exception:  # noqa: BLE001
            return self._max_requests


class RateLimitMiddleware(BaseHTTPMiddleware):
    """限流中间件

    首次请求时根据 `app.state.settings` 选择后端：
    - RATE_LIMIT_STORE=redis 且有 REDIS_URL → RedisRateLimiter（多副本共享）
    - 否则 → 进程内 RateLimiter（默认）
    """

    def __init__(
        self,
        app,
        max_requests: int = 100,
        window_seconds: int = 60,
        redis_client=None,
    ):
        super().__init__(app)
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._redis_client = redis_client
        self._limiter = None  # 懒加载
        self._async_mode = False

    def _ensure_limiter(self, request: Request):
        if self._limiter is not None:
            return
        settings = getattr(request.app.state, "settings", None)
        max_r = self._max_requests
        win = self._window_seconds
        if settings is not None:
            max_r = settings.RATE_LIMIT_MAX_REQUESTS
            win = settings.RATE_LIMIT_WINDOW_SECONDS

        use_redis = False
        if settings is not None and settings.RATE_LIMIT_STORE == "redis":
            redis_client = self._redis_client or getattr(
                request.app.state, "redis_client", None
            )
            if redis_client is not None:
                self._limiter = RedisRateLimiter(redis_client, max_r, win)
                self._async_mode = True
                use_redis = True
                logger.info("限流后端已切换为 Redis（多副本共享）")
        if not use_redis:
            self._limiter = RateLimiter(max_r, win)
            self._async_mode = False

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in _SKIP_PATHS:
            return await call_next(request)

        self._ensure_limiter(request)

        client_id = request.client.host if request.client else "unknown"
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            client_id = forwarded_for.split(",")[0].strip()

        if self._async_mode:
            allowed, remaining = await self._limiter.is_allowed(client_id)
        else:
            allowed = self._limiter.is_allowed(client_id)
            remaining = self._limiter.get_remaining(client_id)

        if not allowed:
            return Response(
                status_code=429,
                content="请求频率超限，请稍后再试",
                headers={
                    "X-RateLimit-Limit": str(self._max_requests),
                    "X-RateLimit-Remaining": str(remaining),
                    "Retry-After": str(self._window_seconds),
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self._max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
