"""追踪后端模块

提供基于 Langfuse v3 SDK 的追踪后端实现（推荐）、已弃用的 LangSmith 后端，
以及统一的工厂函数 create_tracing_backend。
所有 SDK 调用均做防御性降级，失败时回退到内存字典追踪。
"""

import uuid
import warnings
from abc import ABC, abstractmethod
from typing import Any

import structlog

try:
    from langfuse import Langfuse  # type: ignore[import-not-found]
except ImportError:
    Langfuse = None  # type: ignore[assignment, misc]

logger = structlog.get_logger(__name__)


class TracingBackend(ABC):
    """追踪后端基类"""

    @abstractmethod
    async def start_trace(self, name: str, metadata: dict[str, Any] | None = None) -> str:
        """开始追踪，返回追踪ID"""
        ...

    @abstractmethod
    async def end_trace(self, trace_id: str, result: Any | None = None) -> None:
        """结束追踪"""
        ...

    @abstractmethod
    async def log_event(
        self, trace_id: str, event: str, data: dict[str, Any] | None = None
    ) -> None:
        """记录追踪事件"""
        ...


class LangSmithBackend(TracingBackend):
    """LangSmith追踪后端实现

    Deprecated: 请使用 LangfuseBackend
    """

    def __init__(self, api_key: str | None = None, project: str = "agent-infra-capability"):
        warnings.warn(
            "LangSmithBackend 已弃用，请迁移至 LangfuseBackend",
            DeprecationWarning,
            stacklevel=2,
        )
        self._api_key = api_key
        self._project = project
        self._traces: dict[str, dict[str, Any]] = {}
        self._enabled = api_key is not None

    async def start_trace(self, name: str, metadata: dict[str, Any] | None = None) -> str:
        """开始追踪"""
        trace_id = str(uuid.uuid4())
        self._traces[trace_id] = {
            "name": name,
            "metadata": metadata or {},
            "events": [],
            "status": "running",
        }
        if self._enabled:
            try:
                import langsmith

                client = langsmith.Client(api_key=self._api_key)
                self._traces[trace_id]["langsmith_run"] = client
            except ImportError:
                pass
        return trace_id

    async def end_trace(self, trace_id: str, result: Any | None = None) -> None:
        """结束追踪"""
        if trace_id in self._traces:
            self._traces[trace_id]["status"] = "completed"
            self._traces[trace_id]["result"] = result

    async def log_event(
        self, trace_id: str, event: str, data: dict[str, Any] | None = None
    ) -> None:
        """记录追踪事件"""
        if trace_id in self._traces:
            self._traces[trace_id]["events"].append({
                "event": event,
                "data": data or {},
            })


class LangfuseBackend(TracingBackend):
    """Langfuse追踪后端实现（基于 Langfuse v3 SDK）

    未安装 langfuse 依赖或未提供密钥时自动降级为内存字典追踪。
    """

    def __init__(
        self,
        public_key: str | None = None,
        secret_key: str | None = None,
        host: str = "https://cloud.langfuse.com",
    ):
        self._public_key = public_key
        self._secret_key = secret_key
        self._host = host
        self._traces: dict[str, dict[str, Any]] = {}
        self._client: Any | None = None
        self._enabled = (
            public_key is not None and secret_key is not None and Langfuse is not None
        )
        if self._enabled:
            try:
                self._client = Langfuse(
                    public_key=public_key,
                    secret_key=secret_key,
                    host=host,
                )
            except Exception as exc:
                logger.warning("Langfuse客户端初始化失败，降级为内存追踪", error=str(exc))
                self._client = None
                self._enabled = False

    async def start_trace(self, name: str, metadata: dict[str, Any] | None = None) -> str:
        """开始追踪"""
        trace_id = str(uuid.uuid4())
        self._traces[trace_id] = {
            "name": name,
            "metadata": metadata or {},
            "events": [],
            "status": "running",
        }
        if self._enabled and self._client is not None:
            try:
                span = self._client.start_span(name=name, metadata=metadata or {})
                self._traces[trace_id]["langfuse_span"] = span
            except Exception as exc:
                logger.warning("Langfuse开始追踪失败，降级为内存追踪", error=str(exc))
        return trace_id

    async def end_trace(self, trace_id: str, result: Any | None = None) -> None:
        """结束追踪"""
        if trace_id not in self._traces:
            return
        self._traces[trace_id]["status"] = "completed"
        self._traces[trace_id]["result"] = result
        span = self._traces[trace_id].get("langfuse_span")
        if span is not None:
            try:
                span.end()
                if self._client is not None:
                    self._client.flush()
            except Exception as exc:
                logger.warning("Langfuse结束追踪失败", error=str(exc))

    async def log_event(
        self, trace_id: str, event: str, data: dict[str, Any] | None = None
    ) -> None:
        """记录追踪事件"""
        if trace_id not in self._traces:
            return
        self._traces[trace_id]["events"].append({
            "event": event,
            "data": data or {},
        })
        span = self._traces[trace_id].get("langfuse_span")
        if span is not None:
            try:
                if hasattr(span, "create_event"):
                    span.create_event(name=event, metadata=data or {})
                elif hasattr(span, "event"):
                    span.event(name=event, metadata=data or {})
            except Exception as exc:
                logger.warning("Langfuse记录事件失败", error=str(exc))


def create_tracing_backend(backend: str = "langfuse", **kwargs: Any) -> TracingBackend:
    """创建追踪后端的工厂函数

    Args:
        backend: 后端类型，支持 'langfuse'（推荐）与 'langsmith'（已弃用）
        **kwargs: 传递给对应后端构造函数的参数

    Raises:
        ValueError: 未知的后端类型
    """
    if backend == "langfuse":
        return LangfuseBackend(**kwargs)
    if backend == "langsmith":
        return LangSmithBackend(**kwargs)
    raise ValueError(f"未知的追踪后端类型: {backend}，支持 'langfuse' 或 'langsmith'")
