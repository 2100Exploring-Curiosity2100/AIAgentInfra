from abc import ABC, abstractmethod
from typing import List, Optional

from ..models import MemoryItem


class BaseMemory(ABC):
    """记忆基类，所有记忆存储必须继承此类"""

    @abstractmethod
    async def store(self, key: str, item: MemoryItem) -> None:
        """存储记忆条目"""
        ...

    @abstractmethod
    async def retrieve(self, key: str) -> Optional[MemoryItem]:
        """检索记忆条目"""
        ...

    @abstractmethod
    async def search(self, query: str, top_k: int = 5) -> List[MemoryItem]:
        """搜索记忆条目"""
        ...

    @abstractmethod
    async def clear(self) -> None:
        """清空记忆"""
        ...
