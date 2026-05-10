from typing import Dict, Optional

from pydantic import BaseModel, Field


class ResourceQuota(BaseModel):
    """资源配额模型"""
    cpu_limit: float = Field(default=1.0, description="CPU 限制（核心数）")
    memory_limit: str = Field(default="512m", description="内存限制")
    timeout: int = Field(default=60, description="执行超时时间（秒）")


class QuotaManager:
    """资源配额管理器"""

    def __init__(self, default_quota: Optional[ResourceQuota] = None) -> None:
        self._default_quota = default_quota or ResourceQuota()
        self._quotas: Dict[str, ResourceQuota] = {}

    def set_quota(self, sandbox_id: str, quota: ResourceQuota) -> None:
        """为指定沙箱设置资源配额"""
        self._quotas[sandbox_id] = quota

    def get_quota(self, sandbox_id: str) -> ResourceQuota:
        """获取指定沙箱的资源配额，未设置则返回默认配额"""
        return self._quotas.get(sandbox_id, self._default_quota)

    def remove_quota(self, sandbox_id: str) -> None:
        """移除指定沙箱的资源配额"""
        self._quotas.pop(sandbox_id, None)

    @property
    def default_quota(self) -> ResourceQuota:
        """获取默认资源配额"""
        return self._default_quota

    @default_quota.setter
    def default_quota(self, quota: ResourceQuota) -> None:
        """设置默认资源配额"""
        self._default_quota = quota

    def list_quotas(self) -> Dict[str, ResourceQuota]:
        """列出所有资源配额"""
        return dict(self._quotas)
