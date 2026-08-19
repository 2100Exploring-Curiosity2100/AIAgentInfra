"""结构化指标（Prometheus 文本格式）

提供进程内指标采集与 `/metrics` 导出，无需引入额外依赖：
- 请求总数 / 分状态码计数
- 请求延迟直方图（可观测 P50/P95/P99）
- 限流次数、在途请求数、活跃 WebSocket 连接数

`MetricsRegistry` 为单例 `metrics`，由 `MetricsMiddleware` 写入，
`/metrics` 路由读取并渲染为 Prometheus exposition 文本。
"""
import asyncio
import time
from collections import defaultdict

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = structlog.get_logger(__name__)

# 不参与统计的路径
_SKIP_PATHS = frozenset(
    ["/metrics", "/docs", "/openapi.json", "/health", "/health/live", "/health/ready"]
)

_LATENCY_BUCKETS = [0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, float("inf")]


class MetricsRegistry:
    """进程内指标寄存器（协程安全）。"""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.request_count = 0
        self.request_count_by_status: dict[int, int] = defaultdict(int)
        self.latency_sum = 0.0
        self.latency_hist = [0] * len(_LATENCY_BUCKETS)
        self.rate_limited = 0
        self._in_flight = 0

    @property
    def in_flight(self) -> int:
        return self._in_flight

    async def inc_request(self, status: int, latency: float) -> None:
        async with self._lock:
            self.request_count += 1
            self.request_count_by_status[status] += 1
            self.latency_sum += latency
            for i, bucket in enumerate(_LATENCY_BUCKETS):
                if latency <= bucket:
                    self.latency_hist[i] += 1
                    break

    async def inc_rate_limited(self) -> None:
        async with self._lock:
            self.rate_limited += 1

    async def inc_in_flight(self) -> None:
        async with self._lock:
            self._in_flight += 1

    async def dec_in_flight(self) -> None:
        async with self._lock:
            self._in_flight = max(0, self._in_flight - 1)

    def snapshot(self) -> dict:
        return {
            "request_count": self.request_count,
            "by_status": dict(self.request_count_by_status),
            "latency_sum": self.latency_sum,
            "latency_hist": list(self.latency_hist),
            "rate_limited": self.rate_limited,
            "in_flight": self._in_flight,
        }


metrics = MetricsRegistry()


class MetricsMiddleware(BaseHTTPMiddleware):
    """指标采集中间件（最外层，统计整体延迟与在途请求）。"""

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in _SKIP_PATHS:
            return await call_next(request)

        await metrics.inc_in_flight()
        start = time.perf_counter()
        status = 0
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        except Exception:
            status = 500
            raise
        finally:
            latency = time.perf_counter() - start
            await metrics.inc_request(status, latency)
            if status == 429:
                await metrics.inc_rate_limited()
            await metrics.dec_in_flight()


def render_prometheus(app=None) -> str:
    """渲染 Prometheus exposition 文本。"""
    s = metrics.snapshot()
    lines: list[str] = []

    lines.append("# HELP http_requests_total Total HTTP requests.")
    lines.append("# TYPE http_requests_total counter")
    lines.append(f"http_requests_total {s['request_count']}")

    lines.append("# HELP http_requests_by_status_total HTTP requests by status code.")
    lines.append("# TYPE http_requests_by_status_total counter")
    for code, count in sorted(s["by_status"].items()):
        lines.append(f'http_requests_by_status_total{{code="{code}"}} {count}')

    lines.append("# HELP http_request_duration_seconds Request latency histogram.")
    lines.append("# TYPE http_request_duration_seconds histogram")
    cumulative = 0
    for bucket, count in zip(_LATENCY_BUCKETS, s["latency_hist"]):
        cumulative += count
        le = "+Inf" if bucket == float("inf") else f"{bucket}"
        lines.append(f'http_request_duration_seconds_bucket{{le="{le}"}} {cumulative}')
    lines.append(f"http_request_duration_seconds_sum {s['latency_sum']:.6f}")
    lines.append(f"http_request_duration_seconds_count {s['request_count']}")

    lines.append("# HELP http_rate_limited_total Total rate-limited requests.")
    lines.append("# TYPE http_rate_limited_total counter")
    lines.append(f"http_rate_limited_total {s['rate_limited']}")

    lines.append("# HELP app_in_flight_requests Currently in-flight HTTP/WS requests.")
    lines.append("# TYPE app_in_flight_requests gauge")
    lines.append(f"app_in_flight_requests {s['in_flight']}")

    if app is not None:
        ws_manager = getattr(app.state, "ws_manager", None)
        if ws_manager is not None and hasattr(ws_manager, "get_connection_count"):
            lines.append("# HELP app_websocket_connections Active WebSocket connections.")
            lines.append("# TYPE app_websocket_connections gauge")
            lines.append(f"app_websocket_connections {ws_manager.get_connection_count()}")

    return "\n".join(lines) + "\n"
