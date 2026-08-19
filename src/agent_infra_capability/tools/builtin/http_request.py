from typing import Any

from ...models import ToolParameter
from ..base import BaseTool


class HTTPRequestTool(BaseTool):
    """HTTP请求工具"""

    @property
    def name(self) -> str:
        return "http_request"

    @property
    def description(self) -> str:
        return "发送HTTP请求"

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(name="url", type="str", description="请求URL", required=True),
            ToolParameter(
                name="method", type="str", description="请求方法", required=False, default="GET"
            ),
            ToolParameter(
                name="headers", type="dict", description="请求头", required=False, default=None
            ),
            ToolParameter(
                name="body", type="dict", description="请求体", required=False, default=None
            ),
            ToolParameter(
                name="timeout", type="int", description="超时时间（秒）", required=False, default=30
            ),
        ]

    async def execute(self, **kwargs) -> Any:
        url = kwargs.get("url")
        method = kwargs.get("method", "GET").upper()
        headers = kwargs.get("headers")
        body = kwargs.get("body")
        timeout = kwargs.get("timeout", 30)

        try:
            import httpx
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.request(
                    method=method,
                    url=url,
                    headers=headers,
                    json=body,
                )
                return {
                    "status_code": response.status_code,
                    "headers": dict(response.headers),
                    "body": response.text,
                }
        except ImportError:
            import json
            import urllib.request
            req = urllib.request.Request(url, method=method)
            if headers:
                for k, v in headers.items():
                    req.add_header(k, v)
            if body:
                req.data = json.dumps(body).encode("utf-8")
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return {
                        "status_code": resp.status,
                        "headers": dict(resp.headers),
                        "body": resp.read().decode("utf-8"),
                    }
            except Exception as e:
                return {"error": f"请求失败: {str(e)}"}
        except Exception as e:
            return {"error": f"请求失败: {str(e)}"}
