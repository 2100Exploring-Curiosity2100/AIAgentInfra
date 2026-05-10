from abc import ABC, abstractmethod
from typing import Any, Dict, List

from ..models import ToolDefinition, ToolParameter


class BaseTool(ABC):
    """工具基类，所有工具必须继承此类"""

    def __init__(self):
        self._definition = self._build_definition()

    @property
    @abstractmethod
    def name(self) -> str:
        """工具名称"""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """工具描述"""
        ...

    @property
    def parameters(self) -> List[ToolParameter]:
        """工具参数列表"""
        return []

    @property
    def return_type(self) -> str:
        """返回值类型"""
        return "str"

    @abstractmethod
    async def execute(self, **kwargs) -> Any:
        """执行工具逻辑"""
        ...

    def _build_definition(self) -> ToolDefinition:
        """构建工具定义"""
        return ToolDefinition(
            name=self.name,
            description=self.description,
            parameters=self.parameters,
            return_type=self.return_type,
        )

    def get_definition(self) -> ToolDefinition:
        """获取工具定义"""
        return self._definition

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return self._definition.model_dump()
