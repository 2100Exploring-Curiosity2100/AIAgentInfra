"""AI 安全围栏中间件

将 capability 层的 GuardrailPipeline 包装为接入层中间件，对入向请求
做注入检测。默认关闭：仅当环境变量 ENABLE_AI_GUARDRAILS 为真时启用；
capability 层不可用时自动降级为直通（access 层不强依赖 capability）。
"""
import os
from typing import Any

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

try:
    from agent_infra_capability.guardrails import GuardrailPipeline
    _GUARDRAILS_AVAILABLE = True
except ImportError:
    _GUARDRAILS_AVAILABLE = False

logger = structlog.get_logger(__name__)


def guardrails_enabled_from_env() -> bool:
    """读取环境变量 ENABLE_AI_GUARDRAILS（默认 false 不启用）"""
    return os.getenv("ENABLE_AI_GUARDRAILS", "false").strip().lower() in ("1", "true", "yes", "on")


# 懒加载的全局管线（仅构造一次；不可用时为 None 并降级放行）
_PIPELINE = None
_PIPELINE_RESOLVED = False


def _get_pipeline() -> Any | None:
    """获取 GuardrailPipeline 单例；不可用时返回 None。"""
    global _PIPELINE, _PIPELINE_RESOLVED
    if _PIPELINE_RESOLVED:
        return _PIPELINE
    _PIPELINE_RESOLVED = True
    if guardrails_enabled_from_env() and _GUARDRAILS_AVAILABLE:
        try:
            _PIPELINE = GuardrailPipeline()
        except Exception as exc:  # noqa: BLE001
            logger.warning("安全围栏管线初始化失败，已降级为放行", error=str(exc))
            _PIPELINE = None
    return _PIPELINE


async def check_inbound_safe(text: str) -> bool:
    """入向文本安全检测。

    返回 True 表示允许；管线不可用或检测异常时一律降级放行（不阻断业务）。
    仅当 ENABLE_AI_GUARDRAILS=true 且 capability 层可用时才真正拦截。
    """
    if not text:
        return True
    pipeline = _get_pipeline()
    if pipeline is None:
        return True
    try:
        result = await pipeline.check_inbound(text)
        return bool(result.allowed)
    except Exception as exc:  # noqa: BLE001
        logger.warning("安全围栏检测异常，已降级放行", error=str(exc))
        return True


class SafetyMiddleware(BaseHTTPMiddleware):
    """AI 安全围栏中间件

    仅在启用且 GuardrailPipeline 可用时对请求体执行入向检查，
    否则完全直通，行为与未安装本中间件一致。
    """

    def __init__(self, app, pipeline: Any | None = None, enabled: bool | None = None):
        super().__init__(app)
        self._enabled = enabled if enabled is not None else guardrails_enabled_from_env()
        self._logger = logger.bind(component="SafetyMiddleware")
        if pipeline is None and self._enabled and _GUARDRAILS_AVAILABLE:
            pipeline = GuardrailPipeline()
        if self._enabled and pipeline is None:
            self._logger.warning("安全围栏已启用但 capability 层不可用，自动降级为直通")
            self._enabled = False
        self._pipeline = pipeline

    async def dispatch(self, request: Request, call_next) -> Response:
        # 未启用或管道不可用时完全直通
        if not self._enabled or self._pipeline is None:
            return await call_next(request)

        # 跳过健康检查等接口
        if request.url.path in ["/health", "/docs", "/openapi.json"]:
            return await call_next(request)

        # 入向检查：对请求体文本做注入检测
        body = await request.body()
        if body:
            text = body.decode("utf-8", errors="ignore")
            if not await check_inbound_safe(text):
                self._logger.warning(
                    "请求被安全围栏拦截",
                    path=request.url.path,
                )
                return Response(
                    status_code=400,
                    content="请求包含不安全内容，已被安全围栏拦截",
                )

        return await call_next(request)
