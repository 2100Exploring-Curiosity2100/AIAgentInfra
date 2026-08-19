from typing import Any

from ...models import ToolParameter
from ..base import BaseTool


class SearchTool(BaseTool):
    """搜索工具（模拟实现）"""

    @property
    def name(self) -> str:
        return "search"

    @property
    def description(self) -> str:
        return "搜索信息（模拟实现）"

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(name="query", type="str", description="搜索查询", required=True),
            ToolParameter(
                name="top_k", type="int", description="返回结果数量", required=False, default=5
            ),
        ]

    async def execute(self, **kwargs) -> Any:
        query = kwargs.get("query", "")
        top_k = kwargs.get("top_k", 5)
        return {
            "query": query,
            "results": [
                {
                    "title": f"搜索结果 {i+1}",
                    "url": f"https://example.com/result/{i+1}",
                    "snippet": f"这是关于 '{query}' 的模拟搜索结果 {i+1}",
                }
                for i in range(min(top_k, 5))
            ],
            "total": top_k,
        }
