from typing import Any

from ...models import ToolParameter
from ..base import BaseTool


class FileReadTool(BaseTool):
    """文件读取工具"""

    @property
    def name(self) -> str:
        return "file_read"

    @property
    def description(self) -> str:
        return "读取指定文件的内容"

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(name="path", type="str", description="文件路径", required=True),
            ToolParameter(
                name="encoding", type="str", description="文件编码", required=False, default="utf-8"
            ),
        ]

    async def execute(self, **kwargs) -> Any:
        path = kwargs.get("path")
        encoding = kwargs.get("encoding", "utf-8")
        try:
            with open(path, encoding=encoding) as f:
                return f.read()
        except FileNotFoundError:
            return f"错误：文件不存在 - {path}"
        except Exception as e:
            return f"错误：读取文件失败 - {str(e)}"


class FileWriteTool(BaseTool):
    """文件写入工具"""

    @property
    def name(self) -> str:
        return "file_write"

    @property
    def description(self) -> str:
        return "将内容写入指定文件"

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(name="path", type="str", description="文件路径", required=True),
            ToolParameter(name="content", type="str", description="写入内容", required=True),
            ToolParameter(
                name="encoding", type="str", description="文件编码", required=False, default="utf-8"
            ),
            ToolParameter(
                name="mode", type="str", description="写入模式（w/a）", required=False, default="w"
            ),
        ]

    async def execute(self, **kwargs) -> Any:
        path = kwargs.get("path")
        content = kwargs.get("content")
        encoding = kwargs.get("encoding", "utf-8")
        mode = kwargs.get("mode", "w")
        try:
            with open(path, mode, encoding=encoding) as f:
                f.write(content)
            return f"成功写入文件: {path}"
        except Exception as e:
            return f"错误：写入文件失败 - {str(e)}"
