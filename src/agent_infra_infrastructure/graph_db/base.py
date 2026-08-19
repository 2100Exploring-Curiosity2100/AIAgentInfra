from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field


class GraphNode(BaseModel):
    """图节点"""
    id: str = Field(..., description="节点唯一标识")
    label: str = Field(..., description="节点标签")
    properties: dict[str, Any] = Field(default_factory=dict, description="节点属性")


class GraphEdge(BaseModel):
    """图边"""
    source: str = Field(..., description="起始节点 ID")
    target: str = Field(..., description="目标节点 ID")
    type: str = Field(..., description="边类型")
    properties: dict[str, Any] = Field(default_factory=dict, description="边属性")


class BaseGraphStore(ABC):
    """图数据库存储抽象基类"""

    @abstractmethod
    async def connect(self) -> None:
        """建立与图数据库的连接"""
        pass

    @abstractmethod
    async def close(self) -> None:
        """关闭与图数据库的连接"""
        pass

    @abstractmethod
    async def create_node(self, node: GraphNode) -> str:
        """创建或更新节点，返回节点 ID"""
        pass

    @abstractmethod
    async def create_edge(self, edge: GraphEdge) -> str:
        """创建边，返回边标识"""
        pass

    @abstractmethod
    async def get_node(self, node_id: str) -> GraphNode | None:
        """根据 ID 获取节点，不存在返回 None"""
        pass

    @abstractmethod
    async def delete_node(self, node_id: str) -> bool:
        """删除节点及其关联的边，返回是否删除成功"""
        pass

    @abstractmethod
    async def query(
        self, statement: str, params: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """执行原生查询语句（Cypher / nGQL），返回结果记录列表"""
        pass

    @abstractmethod
    async def find_neighbors(
        self, node_id: str, depth: int = 1, edge_type: str | None = None
    ) -> list[GraphNode]:
        """查找指定深度内的邻居节点，可按边类型过滤"""
        pass

    @abstractmethod
    async def upsert_subgraph(self, nodes: list[GraphNode], edges: list[GraphEdge]) -> None:
        """批量插入或更新子图（节点与边）"""
        pass
