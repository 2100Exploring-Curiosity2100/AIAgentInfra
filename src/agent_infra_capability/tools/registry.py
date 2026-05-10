from typing import Any, Dict, List, Optional

import structlog

from .base import BaseTool

logger = structlog.get_logger(__name__)


class ToolRegistry:
    """工具注册中心，管理所有工具的注册、查询和执行"""

    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """注册工具"""
        if tool.name in self._tools:
            logger.warning("工具已存在，将被覆盖", tool_name=tool.name)
        self._tools[tool.name] = tool
        logger.info("工具注册成功", tool_name=tool.name)

    def unregister(self, name: str) -> None:
        """注销工具"""
        if name in self._tools:
            del self._tools[name]
            logger.info("工具注销成功", tool_name=name)
        else:
            logger.warning("工具不存在，无法注销", tool_name=name)

    def get(self, name: str) -> Optional[BaseTool]:
        """获取工具"""
        return self._tools.get(name)

    def list(self) -> List[str]:
        """列出所有已注册的工具名称"""
        return list(self._tools.keys())

    def list_definitions(self) -> List[Dict[str, Any]]:
        """列出所有工具的定义"""
        return [tool.get_definition().model_dump() for tool in self._tools.values()]

    async def execute(self, name: str, **kwargs) -> Any:
        """执行指定工具"""
        tool = self._tools.get(name)
        if tool is None:
            raise ValueError(f"工具不存在: {name}")
        logger.info("执行工具", tool_name=name, params=kwargs)
        try:
            result = await tool.execute(**kwargs)
            logger.info("工具执行成功", tool_name=name)
            return result
        except Exception as e:
            logger.error("工具执行失败", tool_name=name, error=str(e))
            raise
