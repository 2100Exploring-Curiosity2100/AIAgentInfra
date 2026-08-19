"""冲突消解模块

提供 ConflictResolver 抽象基类与三种实现：LastWriteWins（默认）、按 Agent 优先级、
多数票（平票时调用可选 escalate 回调）。所有消解结果记录中文日志，
并可选推送到 TracingBackend。
"""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import structlog
from pydantic import BaseModel, Field

from .coordinator import StateConflict

if TYPE_CHECKING:
    from agent_infra_capability.observability.tracing_backend import TracingBackend

logger = structlog.get_logger(__name__)


class ConflictResolution(BaseModel):
    """冲突消解结果"""

    field: str = Field(..., description="被消解的冲突字段名")
    winner_id: str = Field(..., description="胜出写入方的 Agent ID")
    value: Any = Field(default=None, description="消解后采纳的字段值")
    strategy: str = Field(..., description="所用的消解策略名称")


class ConflictResolver(ABC):
    """冲突消解器基类"""

    strategy_name: str = "base"

    def __init__(self, tracing_backend: "TracingBackend | None" = None) -> None:
        self._tracing = tracing_backend

    @abstractmethod
    async def _pick_winner(self, conflict: StateConflict) -> tuple[str, Any]:
        """从冲突记录中选出胜者，返回 (winner_id, value)"""
        ...

    async def resolve(self, conflict: StateConflict) -> ConflictResolution:
        """消解单个冲突：选出胜者、记录日志并可选推送追踪后端"""
        winner_id, value = await self._pick_winner(conflict)
        resolution = ConflictResolution(
            field=conflict.field,
            winner_id=winner_id,
            value=value,
            strategy=self.strategy_name,
        )
        logger.info(
            "冲突消解完成",
            field=conflict.field,
            winner_id=winner_id,
            strategy=self.strategy_name,
            writers=conflict.writers,
        )
        await self._report_tracing(conflict, resolution)
        return resolution

    async def _report_tracing(
        self, conflict: StateConflict, resolution: ConflictResolution
    ) -> None:
        if self._tracing is None:
            return
        try:
            trace_id = await self._tracing.start_trace(
                "conflict_resolution", {"field": conflict.field}
            )
            await self._tracing.log_event(
                trace_id,
                "冲突消解",
                {
                    "field": conflict.field,
                    "writers": conflict.writers,
                    "winner_id": resolution.winner_id,
                    "strategy": resolution.strategy,
                },
            )
            await self._tracing.end_trace(trace_id, resolution.model_dump())
        except Exception as exc:
            logger.warning("冲突消解追踪上报失败", field=conflict.field, error=str(exc))


class LastWriteWinsResolver(ConflictResolver):
    """最后写入胜出策略（默认）：采纳冲突记录中最后一个写入方的值"""

    strategy_name = "last_write_wins"

    async def _pick_winner(self, conflict: StateConflict) -> tuple[str, Any]:
        return conflict.writers[-1], conflict.values[-1]


class PriorityResolver(ConflictResolver):
    """优先级策略：按 Agent 优先级映射选出胜者，未配置的 Agent 优先级视为 0"""

    strategy_name = "priority"

    def __init__(
        self,
        priorities: dict[str, int],
        tracing_backend: "TracingBackend | None" = None,
    ) -> None:
        super().__init__(tracing_backend=tracing_backend)
        self._priorities = priorities

    async def _pick_winner(self, conflict: StateConflict) -> tuple[str, Any]:
        best_index = max(
            range(len(conflict.writers)),
            key=lambda i: self._priorities.get(conflict.writers[i], 0),
        )
        return conflict.writers[best_index], conflict.values[best_index]


class VotingResolver(ConflictResolver):
    """多数票策略：得票最多的值胜出，平票时调用 escalate 回调（可选注入）"""

    strategy_name = "voting"

    def __init__(
        self,
        escalate: Callable[[StateConflict], Awaitable[tuple[str, Any]]] | None = None,
        tracing_backend: "TracingBackend | None" = None,
    ) -> None:
        super().__init__(tracing_backend=tracing_backend)
        self._escalate = escalate

    async def _pick_winner(self, conflict: StateConflict) -> tuple[str, Any]:
        # 值可能不可哈希（如 dict），用 repr 作为票箱键
        ballots: dict[str, int] = {}
        first_index: dict[str, int] = {}
        for index, value in enumerate(conflict.values):
            key = repr(value)
            ballots[key] = ballots.get(key, 0) + 1
            first_index.setdefault(key, index)

        max_votes = max(ballots.values())
        winners = [key for key, votes in ballots.items() if votes == max_votes]
        if len(winners) == 1:
            index = first_index[winners[0]]
            return conflict.writers[index], conflict.values[index]

        if self._escalate is not None:
            logger.info("多数票平票，升级至 escalate 回调", field=conflict.field)
            return await self._escalate(conflict)

        logger.warning(
            "多数票平票且未配置 escalate 回调，回退为最后写入胜出", field=conflict.field
        )
        return conflict.writers[-1], conflict.values[-1]
