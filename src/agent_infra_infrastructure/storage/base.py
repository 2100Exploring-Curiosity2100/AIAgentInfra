from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class BaseRelationalStore(ABC):
    """关系型数据库抽象基类"""

    @abstractmethod
    async def execute(self, query: str, params: Optional[Dict[str, Any]] = None) -> None:
        """执行 SQL 语句（无返回结果）"""
        pass

    @abstractmethod
    async def fetch_one(self, query: str, params: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """查询单条记录"""
        pass

    @abstractmethod
    async def fetch_all(self, query: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """查询多条记录"""
        pass


class BaseCacheStore(ABC):
    """缓存存储抽象基类"""

    @abstractmethod
    async def get(self, key: str) -> Optional[str]:
        """获取缓存值"""
        pass

    @abstractmethod
    async def set(self, key: str, value: str, ttl: Optional[int] = None) -> None:
        """设置缓存值"""
        pass

    @abstractmethod
    async def delete(self, key: str) -> None:
        """删除缓存值"""
        pass
