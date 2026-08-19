"""多 Agent 共享状态协调器模块

提供字段级版本号（逻辑时钟）的共享状态管理，merge_states 检测同字段并发写入
并产出 StateConflict 冲突记录。
"""

from collections.abc import Mapping
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class FieldVersion(BaseModel):
    """字段级版本记录：(version, writer_id, value)"""

    version: int = Field(..., description="字段版本号（逻辑时钟，每次写入递增）")
    writer_id: str = Field(..., description="最近写入该字段的 Agent ID")
    value: Any = Field(default=None, description="字段当前值")


class StateConflict(BaseModel):
    """同字段并发写入产生的冲突记录"""

    field: str = Field(..., description="发生冲突的字段名")
    writers: list[str] = Field(..., description="并发写入方 Agent ID 列表")
    values: list[Any] = Field(..., description="各写入方提交的值（与 writers 对齐）")
    versions: list[int] = Field(..., description="各写入方提交的版本号（与 writers 对齐）")


class StateCoordinator:
    """多 Agent 共享状态协调器：字段级版本管理与并发写入检测"""

    def __init__(self) -> None:
        self._fields: dict[str, FieldVersion] = {}

    def write_field(self, field: str, value: Any, writer_id: str) -> FieldVersion:
        """写入字段并递增该字段的逻辑时钟"""
        base = self._fields.get(field)
        version = base.version + 1 if base is not None else 1
        record = FieldVersion(version=version, writer_id=writer_id, value=value)
        self._fields[field] = record
        logger.info("共享状态字段写入", field=field, writer_id=writer_id, version=version)
        return record

    def get_field(self, field: str) -> FieldVersion | None:
        """读取字段的版本记录"""
        return self._fields.get(field)

    def snapshot(self) -> dict[str, Any]:
        """返回当前状态快照（字段 -> 值）"""
        return {field: record.value for field, record in self._fields.items()}

    def merge_states(
        self, agent_states: Mapping[str, Mapping[str, Any]]
    ) -> list[StateConflict]:
        """合并多个 Agent 的状态写入（writer_id -> {field: value}）

        同字段仅一个写入方（或多方写入相同值）时直接应用；
        多方并发写入不同值时不应用，产出 StateConflict 记录交由冲突消解器处理。
        """
        proposals: dict[str, list[tuple[str, Any]]] = {}
        for writer_id, state in agent_states.items():
            for field, value in state.items():
                proposals.setdefault(field, []).append((writer_id, value))

        conflicts: list[StateConflict] = []
        for field, entries in proposals.items():
            base = self._fields.get(field)
            proposed_version = base.version + 1 if base is not None else 1
            distinct_values = [value for _, value in entries]
            all_equal = all(value == distinct_values[0] for value in distinct_values)
            if len(entries) == 1 or all_equal:
                writer_id, value = entries[-1]
                self.write_field(field, value, writer_id)
                continue
            conflict = StateConflict(
                field=field,
                writers=[writer_id for writer_id, _ in entries],
                values=[value for _, value in entries],
                versions=[proposed_version] * len(entries),
            )
            conflicts.append(conflict)
            logger.warning(
                "检测到同字段并发写入冲突",
                field=field,
                writers=conflict.writers,
                version=proposed_version,
            )
        return conflicts
