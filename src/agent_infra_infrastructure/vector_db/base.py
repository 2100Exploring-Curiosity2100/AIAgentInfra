import math
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class SearchResult(BaseModel):
    """向量搜索结果"""
    id: str = Field(..., description="文档 ID")
    score: float = Field(..., description="相似度分数")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="文档元数据")


class BaseVectorStore(ABC):
    """向量存储抽象基类"""

    @abstractmethod
    async def upsert(self, id: str, vector: List[float], metadata: Optional[Dict[str, Any]] = None) -> None:
        """插入或更新向量"""
        pass

    @abstractmethod
    async def search(self, vector: List[float], top_k: int = 5) -> List[SearchResult]:
        """搜索最相似的向量"""
        pass

    @abstractmethod
    async def delete(self, ids: List[str]) -> None:
        """删除指定 ID 的向量"""
        pass


def cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    """计算余弦相似度（纯 Python 实现，无外部依赖）"""
    dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot_product / (norm_a * norm_b)
