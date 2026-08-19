from abc import ABC, abstractmethod

from ..models import MemoryItem


class BaseMemory(ABC):
    """记忆基类，所有记忆存储必须继承此类"""

    @abstractmethod
    async def store(self, key: str, item: MemoryItem) -> None:
        """存储记忆条目"""
        ...

    @abstractmethod
    async def retrieve(self, key: str) -> MemoryItem | None:
        """检索记忆条目"""
        ...

    @abstractmethod
    async def search(self, query: str, top_k: int = 5) -> list[MemoryItem]:
        """搜索记忆条目"""
        ...

    @abstractmethod
    async def clear(self) -> None:
        """清空记忆"""
        ...

    async def get_many(self, keys: list[str]) -> list[MemoryItem]:
        """按多个 key 批量获取记忆条目（O11 优化 list_by_session 用）

        默认实现通过 list_all 过滤，子类如有 O(1) 查找能力应覆写以提升性能。
        """
        all_items = await self.list_all()
        key_set = set(keys)
        return [it for it in all_items if it.id in key_set]
