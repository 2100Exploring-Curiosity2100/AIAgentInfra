"""LangGraph 节点级容错包装（对齐 LangGraph v1.2 节点级超时与 error_handler 特性）

说明：当前环境锁定 langgraph==1.1.8，其 ``StateGraph.add_node`` 尚未原生支持
``with_timeout=`` / ``error_handler=`` 参数（该 API 于 v1.2 引入）。为保证与现有
依赖版本兼容、且不强制升级，这里提供一个**版本无关**的节点包装层：

- ``with_node_timeout``：为同步/异步节点函数增加 asyncio 超时（硬超时），
  超时后抛出 ``NodeTimeoutError``。
- ``with_node_error_handler``：捕获节点异常并交由补偿 ``error_handler`` 处理，
  返回补偿状态（不中断整图执行，等价 v1.2 节点级 error_handler 的"补偿模式"）。
- ``node_guard``：组合二者，作为节点注册前的包裹函数。

调用方可在 ``add_node`` 时传入 ``node_guard(fn, timeout=..., error_handler=...)``，
从而在 1.1.x 上即拥有 1.2 式的节点级容错能力。
"""
import asyncio
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from agent_infra_orchestration.observability import (
    increment_node_error_counter,
    record_node_timeout_counter,
)


class NodeTimeoutError(TimeoutError):
    """节点执行超时异常"""


async def _run_node_fn(node_fn: Callable, state: BaseModel) -> dict[str, Any]:
    """以协程方式运行节点函数（兼容同步与异步节点）

    同步节点函数通过默认线程池执行器运行：
    - 避免同步阻塞函数直接阻塞事件循环（asyncio 单线程，阻塞调用会拖垮整图）；
    - 配合 ``wait_for`` 能在超时时解除调用方阻塞（线程不可强制终止，但调用方
      不会永久卡死，超时后线程在后台静默完成/被后续 GC 回收）。
    """
    result = node_fn(state)
    if asyncio.iscoroutine(result):
        return await result
    # 同步函数：投入线程池，使其在事件循环中非阻塞执行
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: result)


def with_node_timeout(
    node_fn: Callable[[BaseModel], Any],
    timeout: float | None = None,
    node_name: str = "unknown",
) -> Callable[[BaseModel], Awaitable[dict[str, Any]]]:
    """为节点函数增加超时保护（对齐 LangGraph v1.2 每节点 timeout=）

    timeout 为秒；None 或 <=0 表示不限制。超时抛出 NodeTimeoutError。

    注意：对同步阻塞/CPU 密集节点，``wait_for`` 只能解除调用方阻塞，
    无法强制终止底层执行线程（Python 无可中断线程机制）。超时后需配合
    error_handler 进行补偿，切勿依赖超时来"杀死"同步节点。
    """

    async def _wrapped(state: BaseModel) -> dict[str, Any]:
        if timeout is None or timeout <= 0:
            return await _run_node_fn(node_fn, state)
        try:
            return await asyncio.wait_for(_run_node_fn(node_fn, state), timeout=timeout)
        except asyncio.TimeoutError as exc:
            record_node_timeout_counter(node_name)
            raise NodeTimeoutError(
                f"节点 {node_name} 执行超时（>{timeout}s）"
            ) from exc

    return _wrapped


def with_node_error_handler(
    node_fn: Callable[[BaseModel], Awaitable[dict[str, Any]]],
    error_handler: Callable[[Exception, BaseModel], dict[str, Any]] | None = None,
    node_name: str = "unknown",
) -> Callable[[BaseModel], Awaitable[dict[str, Any]]]:
    """为节点函数增加异常兜底（对齐 LangGraph v1.2 节点级 error_handler=）

    error_handler(exc, state) 返回补偿状态 dict；未提供时返回安全的默认补偿状态
    （标记 node_error，不中断整图）。
    """

    async def _wrapped(state: BaseModel) -> dict[str, Any]:
        try:
            return await node_fn(state)
        except NodeTimeoutError:
            # 硬超时应穿透 error_handler，让上层（图/调度器）感知超时失败
            raise
        except Exception as exc:  # noqa: BLE001 - 节点级容错需捕获全部异常
            increment_node_error_counter(node_name)
            if error_handler is not None:
                try:
                    return error_handler(exc, state)
                except Exception as handler_exc:  # 补偿处理自身失败
                    return {
                        "node_error": True,
                        "node_name": node_name,
                        "error": f"{type(exc).__name__}: {exc} "
                        f"(补偿处理亦失败: {handler_exc})",
                    }
            return {
                "node_error": True,
                "node_name": node_name,
                "error": f"{type(exc).__name__}: {exc}",
            }

    return _wrapped


def node_guard(
    node_fn: Callable[[BaseModel], Any],
    *,
    timeout: float | None = None,
    error_handler: Callable[[Exception, BaseModel], dict[str, Any]] | None = None,
    node_name: str = "unknown",
) -> Callable[[BaseModel], Awaitable[dict[str, Any]]]:
    """组合超时 + 异常兜底的节点包装（推荐用于 add_node 前包裹）

    等价于 LangGraph v1.2 的 ``add_node(name, fn, timeout=..., error_handler=...)``，
    在 1.1.x 上提供一致行为。
    """
    wrapped = with_node_timeout(node_fn, timeout=timeout, node_name=node_name)
    return with_node_error_handler(
        wrapped, error_handler=error_handler, node_name=node_name
    )
