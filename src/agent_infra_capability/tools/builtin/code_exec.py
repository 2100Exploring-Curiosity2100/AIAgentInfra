import asyncio
from typing import Any

from ...models import ToolParameter
from ..base import BaseTool


class CodeExecuteTool(BaseTool):
    """代码执行工具，在受限环境中执行Python代码"""

    @property
    def name(self) -> str:
        return "code_execute"

    @property
    def description(self) -> str:
        return "在受限环境中执行Python代码"

    @property
    def parameters(self) -> list[ToolParameter]:
        return [
            ToolParameter(name="code", type="str", description="要执行的Python代码", required=True),
            ToolParameter(
                name="timeout", type="int", description="超时时间（秒）", required=False, default=10
            ),
        ]

    async def execute(self, **kwargs) -> Any:
        code = kwargs.get("code", "")
        timeout = kwargs.get("timeout", 10)

        restricted_globals = {
            "__builtins__": {
                "print": print,
                "len": len,
                "range": range,
                "str": str,
                "int": int,
                "float": float,
                "list": list,
                "dict": dict,
                "tuple": tuple,
                "set": set,
                "bool": bool,
                "abs": abs,
                "min": min,
                "max": max,
                "sum": sum,
                "sorted": sorted,
                "enumerate": enumerate,
                "zip": zip,
                "map": map,
                "filter": filter,
                "isinstance": isinstance,
                "type": type,
                "round": round,
                "reversed": reversed,
                "any": any,
                "all": all,
                "chr": chr,
                "ord": ord,
                "hex": hex,
                "bin": bin,
                "oct": oct,
                "pow": pow,
                "divmod": divmod,
                "hash": hash,
                "id": id,
                "repr": repr,
                "format": format,
                "hasattr": hasattr,
                "getattr": getattr,
                "setattr": setattr,
            }
        }

        output_lines = []

        def custom_print(*args, **kwargs):
            output_lines.append(" ".join(str(a) for a in args))

        restricted_globals["__builtins__"]["print"] = custom_print

        try:
            loop = asyncio.get_event_loop()
            result = await asyncio.wait_for(
                loop.run_in_executor(
                    None,
                    self._exec_code,
                    code,
                    restricted_globals,
                ),
                timeout=timeout,
            )
            if output_lines:
                return {"output": "\n".join(output_lines), "result": result}
            return {"output": "", "result": result}
        except asyncio.TimeoutError:
            return {"error": f"代码执行超时（{timeout}秒）"}
        except Exception as e:
            return {"error": f"代码执行失败: {str(e)}"}

    @staticmethod
    def _exec_code(code: str, globals_dict: dict) -> Any:
        """在受限环境中执行代码"""
        local_vars = {}
        exec(code, globals_dict, local_vars)
        return local_vars.get("result", None)
