from typing import Any, Dict, List, Optional

import structlog

from .base import BaseTool
from ..models import ToolParameter

logger = structlog.get_logger(__name__)


class MCPToolAdapter(BaseTool):
    """MCP协议工具适配器，将MCP工具包装为BaseTool实例"""

    def __init__(
        self,
        tool_name: str,
        tool_description: str,
        tool_parameters: Optional[List[ToolParameter]] = None,
        tool_config: Optional[Dict[str, Any]] = None,
    ):
        self._tool_name = tool_name
        self._tool_description = tool_description
        self._tool_parameters = tool_parameters or []
        self._tool_config = tool_config or {}
        super().__init__()

    @property
    def name(self) -> str:
        return self._tool_name

    @property
    def description(self) -> str:
        return self._tool_description

    @property
    def parameters(self) -> List[ToolParameter]:
        return self._tool_parameters

    async def execute(self, **kwargs) -> Any:
        """执行MCP工具调用（模拟实现）"""
        logger.info("执行MCP工具", tool_name=self._tool_name, params=kwargs)
        return {
            "tool": self._tool_name,
            "params": kwargs,
            "result": f"MCP工具 {self._tool_name} 执行结果（模拟）",
            "config": self._tool_config,
        }


def register_mcp_tool(tool_config: Dict[str, Any]) -> MCPToolAdapter:
    """根据配置动态创建MCP工具适配器实例"""
    name = tool_config.get("name", "unknown_mcp_tool")
    description = tool_config.get("description", "MCP工具")
    parameters = []
    for param in tool_config.get("parameters", []):
        parameters.append(
            ToolParameter(
                name=param.get("name", ""),
                type=param.get("type", "str"),
                description=param.get("description", ""),
                required=param.get("required", True),
                default=param.get("default"),
            )
        )
    adapter = MCPToolAdapter(
        tool_name=name,
        tool_description=description,
        tool_parameters=parameters,
        tool_config=tool_config,
    )
    logger.info("MCP工具适配器创建成功", tool_name=name)
    return adapter
