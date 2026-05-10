"""限流保护中间件

提供 API 限流保护，防止恶意请求和过载
"""
import time
from typing import Any, Dict, Optional

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = structlog.get_logger(__name__)


class RateLimiter:
    """限流器

    基于滑动窗口的限流算法
    """

    def __init__(self, max_requests: int = 100, window_seconds: int = 60):
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._requests: Dict[str, list] = {}
        self._logger = logger.bind(component="RateLimiter")

    def is_allowed(self, client_id: str) -> bool:
        """检查是否允许请求

        Args:
            client_id: 客户端标识（IP 或用户ID）

        Returns:
            是否允许
        """
        now = time.time()

        if client_id not in self._requests:
            self._requests[client_id] = []

        # 清理过期请求
        self._requests[client_id] = [
            req_time for req_time in self._requests[client_id]
            if now - req_time < self._window_seconds
        ]

        # 检查是否超过限制
        if len(self._requests[client_id]) >= self._max_requests:
            self._logger.warning(
                "请求频率超限",
                client_id=client_id,
                current_count=len(self._requests[client_id]),
                max_requests=self._max_requests,
            )
            return False

        # 记录当前请求
        self._requests[client_id].append(now)
        return True

    def get_remaining(self, client_id: str) -> int:
        """获取剩余请求数

        Args:
            client_id: 客户端标识

        Returns:
            剩余请求数
        """
        now = time.time()

        if client_id not in self._requests:
            return self._max_requests

        current_requests = [
            req_time for req_time in self._requests[client_id]
            if now - req_time < self._window_seconds
        ]

        return max(0, self._max_requests - len(current_requests))

    def reset(self, client_id: Optional[str] = None) -> None:
        """重置限流计数

        Args:
            client_id: 客户端标识，为 None 时重置所有
        """
        if client_id:
            self._requests.pop(client_id, None)
        else:
            self._requests.clear()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """限流中间件"""

    def __init__(self, app, max_requests: int = 100, window_seconds: int = 60):
        super().__init__(app)
        self._rate_limiter = RateLimiter(max_requests, window_seconds)

    async def dispatch(self, request: Request, call_next) -> Response:
        # 跳过健康检查等接口
        if request.url.path in ["/health", "/docs", "/openapi.json"]:
            return await call_next(request)

        # 获取客户端标识
        client_id = request.client.host if request.client else "unknown"
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            client_id = forwarded_for.split(",")[0].strip()

        # 检查限流
        if not self._rate_limiter.is_allowed(client_id):
            remaining = self._rate_limiter.get_remaining(client_id)
            return Response(
                status_code=429,
                content="请求频率超限，请稍后再试",
                headers={
                    "X-RateLimit-Limit": str(self._rate_limiter._max_requests),
                    "X-RateLimit-Remaining": str(remaining),
                    "Retry-After": str(self._rate_limiter._window_seconds),
                }
            )

        # 执行请求
        response = await call_next(request)

        # 添加限流头
        remaining = self._rate_limiter.get_remaining(client_id)
        response.headers["X-RateLimit-Limit"] = str(self._rate_limiter._max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

        return response
