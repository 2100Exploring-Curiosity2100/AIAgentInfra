from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class TracingBackend(ABC):
    """追踪后端基类"""

    @abstractmethod
    async def start_trace(self, name: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        """开始追踪，返回追踪ID"""
        ...

    @abstractmethod
    async def end_trace(self, trace_id: str, result: Optional[Any] = None) -> None:
        """结束追踪"""
        ...

    @abstractmethod
    async def log_event(self, trace_id: str, event: str, data: Optional[Dict[str, Any]] = None) -> None:
        """记录追踪事件"""
        ...


class LangSmithBackend(TracingBackend):
    """LangSmith追踪后端实现"""

    def __init__(self, api_key: Optional[str] = None, project: str = "agent-infra-capability"):
        self._api_key = api_key
        self._project = project
        self._traces: Dict[str, Dict[str, Any]] = {}
        self._enabled = api_key is not None

    async def start_trace(self, name: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        """开始追踪"""
        import uuid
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

    async def end_trace(self, trace_id: str, result: Optional[Any] = None) -> None:
        """结束追踪"""
        if trace_id in self._traces:
            self._traces[trace_id]["status"] = "completed"
            self._traces[trace_id]["result"] = result

    async def log_event(self, trace_id: str, event: str, data: Optional[Dict[str, Any]] = None) -> None:
        """记录追踪事件"""
        if trace_id in self._traces:
            self._traces[trace_id]["events"].append({
                "event": event,
                "data": data or {},
            })


class LangfuseBackend(TracingBackend):
    """Langfuse追踪后端实现"""

    def __init__(
        self,
        public_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        host: str = "https://cloud.langfuse.com",
    ):
        self._public_key = public_key
        self._secret_key = secret_key
        self._host = host
        self._traces: Dict[str, Dict[str, Any]] = {}
        self._enabled = public_key is not None and secret_key is not None

    async def start_trace(self, name: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        """开始追踪"""
        import uuid
        trace_id = str(uuid.uuid4())
        self._traces[trace_id] = {
            "name": name,
            "metadata": metadata or {},
            "events": [],
            "status": "running",
        }
        if self._enabled:
            try:
                from langfuse import Langfuse
                langfuse_client = Langfuse(
                    publicKey=self._public_key,
                    secretKey=self._secret_key,
                    host=self._host,
                )
                self._traces[trace_id]["langfuse_trace"] = langfuse_client.trace(
                    name=name, metadata=metadata or {}
                )
            except ImportError:
                pass
        return trace_id

    async def end_trace(self, trace_id: str, result: Optional[Any] = None) -> None:
        """结束追踪"""
        if trace_id in self._traces:
            self._traces[trace_id]["status"] = "completed"
            self._traces[trace_id]["result"] = result

    async def log_event(self, trace_id: str, event: str, data: Optional[Dict[str, Any]] = None) -> None:
        """记录追踪事件"""
        if trace_id in self._traces:
            self._traces[trace_id]["events"].append({
                "event": event,
                "data": data or {},
            })
