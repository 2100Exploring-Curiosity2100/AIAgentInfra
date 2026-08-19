"""缓存策略中间件

提供 API 响应缓存，减少重复计算
"""
import hashlib
import time
from typing import Any

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = structlog.get_logger(__name__)


class CacheStrategy:
    """缓存策略

    支持不同缓存策略的配置
    """

    def __init__(
        self,
        default_ttl: int = 300,
        max_cache_size: int = 1000,
        exclude_methods: set[str] | None = None,
        exclude_paths: set[str] | None = None,
    ):
        self._default_ttl = default_ttl
        self._max_cache_size = max_cache_size
        self._exclude_methods = exclude_methods or {"POST", "PUT", "DELETE", "PATCH"}
        self._exclude_paths = exclude_paths or set()
        self._cache: dict[str, dict[str, Any]] = {}
        self._access_times: dict[str, float] = {}
        self._logger = logger.bind(component="CacheStrategy")

    def should_cache(self, request: Request) -> bool:
        """判断是否应该缓存

        Args:
            request: 请求对象

        Returns:
            是否应该缓存
        """
        # 排除指定方法
        if request.method in self._exclude_methods:
            return False

        # 排除指定路径
        if request.url.path in self._exclude_paths:
            return False

        # 排除带认证头的请求
        if "Authorization" in request.headers:
            return False

        return True

    def get_cache_key(self, request: Request) -> str:
        """生成缓存键

        Args:
            request: 请求对象

        Returns:
            缓存键

        注意：必须将租户标识（X-API-Key）纳入缓存键，否则不同密钥的请求会命中
        同一份缓存，造成聊天历史等敏感数据跨租户泄漏。
        """
        key_parts = [
            request.method,
            request.url.path,
            str(request.query_params),
            # 租户隔离：不同 API Key 使用不同缓存分区
            request.headers.get("X-API-Key", ""),
        ]
        key_str = "|".join(key_parts)
        return hashlib.sha256(key_str.encode()).hexdigest()

    def get(self, key: str) -> dict[str, Any] | None:
        """获取缓存

        Args:
            key: 缓存键

        Returns:
            缓存数据，过期返回 None
        """
        if key not in self._cache:
            return None

        cache_entry = self._cache[key]
        now = time.time()

        # 检查是否过期
        if now - cache_entry["timestamp"] > cache_entry["ttl"]:
            self._logger.debug("缓存已过期", key=key)
            del self._cache[key]
            del self._access_times[key]
            return None

        # 更新访问时间
        self._access_times[key] = now
        self._logger.debug("缓存命中", key=key)
        return cache_entry

    def set(self, key: str, response_data: dict[str, Any], ttl: int | None = None) -> None:
        """设置缓存

        Args:
            key: 缓存键
            response_data: 响应数据
            ttl: 过期时间（秒）
        """
        # 检查缓存大小
        if len(self._cache) >= self._max_cache_size:
            self._evict_oldest()

        self._cache[key] = {
            "data": response_data,
            "timestamp": time.time(),
            "ttl": ttl or self._default_ttl,
        }
        self._access_times[key] = time.time()
        self._logger.debug("缓存已设置", key=key, ttl=ttl or self._default_ttl)

    def invalidate(self, key: str) -> None:
        """使缓存失效

        Args:
            key: 缓存键
        """
        if key in self._cache:
            del self._cache[key]
        if key in self._access_times:
            del self._access_times[key]

    def invalidate_by_path(self, path: str) -> None:
        """使指定路径的所有缓存失效

        Args:
            path: 路径
        """
        keys_to_remove = []
        for key, entry in self._cache.items():
            cached_path = entry.get("data", {}).get("path", "")
            if not cached_path:
                continue
            if cached_path == path or cached_path.startswith(path):
                keys_to_remove.append(key)

        for key in keys_to_remove:
            del self._cache[key]
            if key in self._access_times:
                del self._access_times[key]
        self._logger.debug("已按路径清除缓存", path=path, count=len(keys_to_remove))

    def clear(self) -> None:
        """清除所有缓存"""
        self._cache.clear()
        self._access_times.clear()

    def _evict_oldest(self) -> None:
        """淘汰最久未访问的缓存"""
        if not self._access_times:
            return

        oldest_key = min(self._access_times, key=self._access_times.get)
        if oldest_key in self._cache:
            del self._cache[oldest_key]
        if oldest_key in self._access_times:
            del self._access_times[oldest_key]
        self._logger.debug("已淘汰最旧缓存", key=oldest_key)


class CacheMiddleware(BaseHTTPMiddleware):
    """缓存中间件"""

    def __init__(
        self,
        app,
        default_ttl: int = 300,
        max_cache_size: int = 1000,
    ):
        super().__init__(app)
        self._cache_strategy = CacheStrategy(default_ttl, max_cache_size)

    async def dispatch(self, request: Request, call_next) -> Response:
        # 判断是否应该缓存
        if not self._cache_strategy.should_cache(request):
            return await call_next(request)

        # 生成缓存键
        cache_key = self._cache_strategy.get_cache_key(request)

        # 尝试获取缓存
        cached = self._cache_strategy.get(cache_key)
        if cached:
            return Response(
                content=cached["data"]["content"],
                status_code=cached["data"]["status_code"],
                headers={
                    **cached["data"]["headers"],
                    "X-Cache": "HIT",
                },
            )

        # 执行请求
        response = await call_next(request)

        # 缓存成功的响应
        if response.status_code == 200:
            body = b""
            async for chunk in response.body_iterator:
                body += chunk

            self._cache_strategy.set(cache_key, {
                "content": body.decode(),
                "status_code": response.status_code,
                "headers": dict(response.headers),
            })

            # 重新构造响应
            return Response(
                content=body,
                status_code=response.status_code,
                headers={
                    **response.headers,
                    "X-Cache": "MISS",
                },
            )

        return response
