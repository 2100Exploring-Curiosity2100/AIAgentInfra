from abc import ABC, abstractmethod
from typing import Any, Dict, Optional


class BaseComputeManager(ABC):
    """计算资源管理抽象基类"""

    @abstractmethod
    async def execute_code(
        self,
        code: str,
        language: str = "python",
        timeout: Optional[int] = None,
    ) -> str:
        """在沙箱中执行代码"""
        pass

    @abstractmethod
    async def create_sandbox(self, config: Optional[Dict[str, Any]] = None) -> str:
        """创建沙箱环境，返回沙箱 ID"""
        pass

    @abstractmethod
    async def destroy_sandbox(self, sandbox_id: str) -> None:
        """销毁沙箱环境"""
        pass
