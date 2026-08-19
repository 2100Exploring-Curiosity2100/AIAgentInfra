"""Cube 沙箱计算后端（E2B 兼容 REST API）

通过 httpx 调用 E2B 兼容的沙箱服务，支持创建/执行/快照/恢复/克隆/销毁。
"""

from typing import Any

import httpx
import structlog

from ..models import ComputeConfig
from .base import BaseComputeManager

logger = structlog.stdlib.get_logger(__name__)


class CubeSandboxManager(BaseComputeManager):
    """Cube 沙箱管理器，通过 E2B 兼容 REST API 管理远程沙箱"""

    def __init__(self, config: ComputeConfig) -> None:
        if not config.sandbox_endpoint:
            raise ValueError("Cube 沙箱后端需要配置 sandbox_endpoint")
        self.config = config
        self._default_sandbox_id: str | None = None

    def _headers(self) -> dict[str, str]:
        """构造请求头，包含 Bearer 认证"""
        headers: dict[str, str] = {}
        if self.config.sandbox_api_key:
            headers["Authorization"] = f"Bearer {self.config.sandbox_api_key}"
        return headers

    async def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """发送请求并返回 JSON 响应，HTTP 状态码错误与网络异常统一抛 RuntimeError"""
        base_url = self.config.sandbox_endpoint or ""
        try:
            async with httpx.AsyncClient(
                base_url=base_url,
                headers=self._headers(),
                timeout=float(self.config.timeout),
            ) as client:
                response = await client.request(method, path, json=payload)
        except httpx.HTTPError as exc:
            logger.warning(
                "Cube 沙箱网络请求失败", method=method, path=path, error=str(exc)
            )
            raise RuntimeError(f"Cube 沙箱网络异常: {method} {path}") from exc
        if response.status_code >= 400:
            raise RuntimeError(
                f"Cube 沙箱 API 调用失败，状态码 {response.status_code}: {method} {path}"
            )
        try:
            data = response.json()
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    async def execute_code(
        self,
        code: str,
        language: str = "python",
        timeout: int | None = None,
    ) -> str:
        """在 Cube 沙箱中执行代码，无沙箱时自动创建"""
        sandbox_id = self._default_sandbox_id
        if sandbox_id is None:
            sandbox_id = await self.create_sandbox()
            self._default_sandbox_id = sandbox_id
        data = await self._request(
            "POST",
            f"/sandboxes/{sandbox_id}/execute",
            payload={
                "code": code,
                "language": language,
                "timeout": timeout or self.config.timeout,
            },
        )
        return str(data.get("output", ""))

    async def create_sandbox(self, config: dict[str, Any] | None = None) -> str:
        """创建 Cube 沙箱，返回沙箱 ID"""
        data = await self._request("POST", "/sandboxes", payload=config or {})
        sandbox_id = str(data.get("sandbox_id") or data.get("id") or "")
        if not sandbox_id:
            raise RuntimeError("Cube 沙箱 API 未返回沙箱 ID")
        logger.info("已创建 Cube 沙箱", sandbox_id=sandbox_id)
        return sandbox_id

    async def snapshot(self, sandbox_id: str) -> str:
        """为沙箱创建快照，返回快照 ID"""
        data = await self._request("POST", f"/sandboxes/{sandbox_id}/snapshot")
        snapshot_id = str(data.get("snapshot_id") or data.get("id") or "")
        logger.info("已创建沙箱快照", sandbox_id=sandbox_id, snapshot_id=snapshot_id)
        return snapshot_id

    async def restore(self, sandbox_id: str, snapshot_id: str) -> bool:
        """将沙箱恢复到指定快照"""
        data = await self._request(
            "POST",
            f"/sandboxes/{sandbox_id}/restore",
            payload={"snapshot_id": snapshot_id},
        )
        logger.info("已恢复沙箱快照", sandbox_id=sandbox_id, snapshot_id=snapshot_id)
        return bool(data.get("success", True))

    async def clone(self, sandbox_id: str) -> str:
        """克隆沙箱，返回新沙箱 ID"""
        data = await self._request("POST", f"/sandboxes/{sandbox_id}/clone")
        new_id = str(data.get("sandbox_id") or data.get("id") or "")
        logger.info("已克隆 Cube 沙箱", source=sandbox_id, cloned=new_id)
        return new_id

    async def destroy(self, sandbox_id: str) -> bool:
        """销毁沙箱"""
        await self._request("DELETE", f"/sandboxes/{sandbox_id}")
        if self._default_sandbox_id == sandbox_id:
            self._default_sandbox_id = None
        logger.info("已销毁 Cube 沙箱", sandbox_id=sandbox_id)
        return True

    async def destroy_sandbox(self, sandbox_id: str) -> None:
        """销毁沙箱（BaseComputeManager 接口）"""
        await self.destroy(sandbox_id)
