"""审计日志模块（哈希链防篡改）

提供带 SHA-256 哈希链的审计日志：每条日志的 entry_hash 由前条哈希与
本条规范化 JSON（不含 entry_hash 自身）计算得出，任一条被篡改都会
导致全链校验失败。内置内存与 JSONL 文件（批量缓冲）两种实现。
"""

import asyncio
import hashlib
import json
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)

GENESIS_HASH = "0" * 64


class AuditLogEntry(BaseModel):
    """审计日志条目（哈希链防篡改）"""

    actor: str = Field(description="操作者（系统组件或用户标识）")
    action: str = Field(description="执行的动作")
    resource: str = Field(description="操作的资源")
    result: str = Field(description="操作结果")
    decision_chain: list[dict[str, Any]] = Field(
        default_factory=list, description="决策链（供审计追溯）"
    )
    data_classification: str | None = Field(default=None, description="涉及数据的分级标签")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), description="记录时间（UTC）"
    )
    prev_hash: str = Field(default=GENESIS_HASH, description="前条日志哈希")
    entry_hash: str = Field(default="", description="本条日志哈希")

    def compute_hash(self) -> str:
        """计算链式哈希：sha256(前条哈希 + 本条规范化 JSON（不含 entry_hash 自身）)"""
        payload = self.model_dump(mode="json", exclude={"entry_hash"})
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256((self.prev_hash + canonical).encode("utf-8")).hexdigest()


class AuditLogger(ABC):
    """审计日志记录器抽象基类"""

    @abstractmethod
    async def log(
        self,
        actor: str,
        action: str,
        resource: str,
        result: str,
        decision_chain: list[dict[str, Any]] | None = None,
        data_classification: str | None = None,
    ) -> AuditLogEntry:
        """追加一条审计日志并返回带链式哈希的完整条目"""
        ...

    @abstractmethod
    async def verify_chain(self) -> bool:
        """重算全链哈希校验完整性，任一条被篡改即返回 False"""
        ...

    @abstractmethod
    async def close(self) -> None:
        """关闭记录器并强制落盘缓冲数据"""
        ...

    @staticmethod
    def _build_entry(
        prev_hash: str,
        actor: str,
        action: str,
        resource: str,
        result: str,
        decision_chain: list[dict[str, Any]] | None,
        data_classification: str | None,
    ) -> AuditLogEntry:
        """构造条目并计算链式哈希"""
        entry = AuditLogEntry(
            actor=actor,
            action=action,
            resource=resource,
            result=result,
            decision_chain=decision_chain or [],
            data_classification=data_classification,
            prev_hash=prev_hash,
        )
        entry.entry_hash = entry.compute_hash()
        return entry

    @staticmethod
    def _verify_entries(entries: list[AuditLogEntry]) -> bool:
        """重算给定条目序列的哈希链，任一环不一致即判定失败"""
        prev_hash = GENESIS_HASH
        for index, entry in enumerate(entries):
            if entry.prev_hash != prev_hash or entry.compute_hash() != entry.entry_hash:
                logger.warning("审计哈希链校验失败", index=index, action=entry.action)
                return False
            prev_hash = entry.entry_hash
        return True


class InMemoryAuditLogger(AuditLogger):
    """内存审计日志记录器（追加列表实现）"""

    def __init__(self) -> None:
        self._entries: list[AuditLogEntry] = []
        self._logger = logger.bind(component="InMemoryAuditLogger")

    @property
    def entries(self) -> list[AuditLogEntry]:
        """当前全部审计条目"""
        return list(self._entries)

    async def log(
        self,
        actor: str,
        action: str,
        resource: str,
        result: str,
        decision_chain: list[dict[str, Any]] | None = None,
        data_classification: str | None = None,
    ) -> AuditLogEntry:
        """追加一条审计日志到内存链尾"""
        prev_hash = self._entries[-1].entry_hash if self._entries else GENESIS_HASH
        entry = self._build_entry(
            prev_hash, actor, action, resource, result, decision_chain, data_classification
        )
        self._entries.append(entry)
        return entry

    async def verify_chain(self) -> bool:
        """重算内存全链哈希校验完整性"""
        return self._verify_entries(self._entries)

    async def close(self) -> None:
        """内存实现无需落盘，空操作"""
        return None


class FileAuditLogger(AuditLogger):
    """文件审计日志记录器（JSONL 追加写 + 批量缓冲）

    条目先入内存缓冲，达到 buffer_size 时批量落盘（asyncio.to_thread
    执行同步小缓冲写，不引入额外依赖）；close() 时强制 flush。
    """

    def __init__(self, file_path: str | Path, buffer_size: int = 10):
        self._file_path = Path(file_path)
        self._buffer_size = max(1, buffer_size)
        self._buffer: list[AuditLogEntry] = []
        self._last_hash = GENESIS_HASH
        self._lock = asyncio.Lock()
        self._logger = logger.bind(component="FileAuditLogger", file=str(self._file_path))

    async def log(
        self,
        actor: str,
        action: str,
        resource: str,
        result: str,
        decision_chain: list[dict[str, Any]] | None = None,
        data_classification: str | None = None,
    ) -> AuditLogEntry:
        """追加一条审计日志到缓冲，达到阈值时批量落盘"""
        async with self._lock:
            entry = self._build_entry(
                self._last_hash, actor, action, resource, result,
                decision_chain, data_classification,
            )
            self._last_hash = entry.entry_hash
            self._buffer.append(entry)
            if len(self._buffer) >= self._buffer_size:
                await self._flush_locked()
        return entry

    async def flush(self) -> None:
        """强制将缓冲条目落盘"""
        async with self._lock:
            await self._flush_locked()

    async def _flush_locked(self) -> None:
        """落盘缓冲条目（调用方须已持有锁）"""
        if not self._buffer:
            return
        lines = [entry.model_dump_json() for entry in self._buffer]
        await asyncio.to_thread(self._append_lines, lines)
        self._buffer.clear()
        self._logger.debug("审计日志批量落盘", count=len(lines))

    def _append_lines(self, lines: list[str]) -> None:
        """同步 JSONL 追加写"""
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        with self._file_path.open("a", encoding="utf-8") as f:
            for line in lines:
                f.write(line + "\n")

    def _read_entries(self) -> list[AuditLogEntry]:
        """同步读取全部已落盘条目"""
        if not self._file_path.exists():
            return []
        entries: list[AuditLogEntry] = []
        with self._file_path.open("r", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if line:
                    entries.append(AuditLogEntry.model_validate_json(line))
        return entries

    async def verify_chain(self) -> bool:
        """先落盘缓冲，再重算文件全链哈希校验完整性"""
        await self.flush()
        entries = await asyncio.to_thread(self._read_entries)
        return self._verify_entries(entries)

    async def close(self) -> None:
        """关闭记录器，强制落盘剩余缓冲"""
        await self.flush()
