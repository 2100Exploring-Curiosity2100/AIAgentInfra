"""Active Memory 主动记忆机制

灵感来源：OpenClaw v2026.8.1-beta.2 Active Memory
核心能力：在每轮对话前主动检索相关记忆，自动注入上下文，而非被动等待查询

上游演进参考（v2026.4.10 → v2026.8.1-beta.2）：
- Memory Core 启动修复，避免致命重启循环
- 状态隔离存储 + 崩溃可恢复快照（SQLite 检查点）
- 会话回退与分支：支持消息级倒带 / 分叉后的记忆一致性
"""
import hashlib
import time
from collections import OrderedDict
from enum import Enum
from typing import Any

import structlog

from agent_infra_capability.memory.manager import MemoryManager
from agent_infra_capability.models import MemoryItem, MemoryType
from agent_infra_orchestration.observability.metrics import (
    increment_memory_recall_counter,
    increment_memory_recall_error_counter,
)

logger = structlog.get_logger(__name__)

# 召回缓存单会话的默认最大条目数，超过后按 LRU 淘汰最久未访问的缓存项
DEFAULT_RECALL_CACHE_MAX_ITEMS = 200


class RecallMode(str, Enum):
    """记忆召回模式"""
    RECENT = "recent"
    RELEVANT = "relevant"
    FULL = "full"


class ActiveMemoryConfig:
    """Active Memory 配置"""

    def __init__(
        self,
        enabled: bool = True,
        recall_mode: RecallMode = RecallMode.RECENT,
        max_recall_items: int = 5,
        max_summary_chars: int = 500,
        timeout_ms: int = 15000,
        auto_store: bool = True,
        prompt_style: str = "balanced",
        recall_cache_max_items: int = DEFAULT_RECALL_CACHE_MAX_ITEMS,
    ):
        self.enabled = enabled
        self.recall_mode = recall_mode
        self.max_recall_items = max_recall_items
        self.max_summary_chars = max_summary_chars
        self.timeout_ms = timeout_ms
        self.auto_store = auto_store
        self.prompt_style = prompt_style
        self.recall_cache_max_items = max(1, recall_cache_max_items)


class ActiveMemoryEngine:
    """Active Memory 主动记忆引擎

    核心机制：
    - 主动召回：每轮对话前自动检索相关记忆
    - 自动存储：对话结束后自动将关键信息存入记忆
    - 分层检索：从短期/情景/语义三层记忆中分别检索
    - 上下文注入：将检索到的记忆格式化为上下文注入到提示中
    - 冷启动处理：首次对话时提供默认上下文
    """

    def __init__(
        self,
        memory_manager: MemoryManager | None = None,
        config: ActiveMemoryConfig | None = None,
    ):
        self._memory_manager = memory_manager or MemoryManager()
        self._config = config or ActiveMemoryConfig()
        # 使用 OrderedDict 实现 LRU：命中缓存或写入时移动到末尾，超限淘汰最久未访问
        self._recall_cache: "OrderedDict[str, list[MemoryItem]]" = OrderedDict()
        # 会话回合计数器：用于崩溃快照与消息级倒带（OpenClaw v2026.8 会话回退特性）
        self._session_turns: dict[str, int] = {}
        self._stats = {
            "total_recalls": 0,
            "cache_hits": 0,
            "items_recalled": 0,
            "items_stored": 0,
        }
        self._logger = logger.bind(component="ActiveMemoryEngine")

    @property
    def config(self) -> ActiveMemoryConfig:
        return self._config

    def update_config(self, config: ActiveMemoryConfig) -> None:
        """O7 热更新：替换召回配置，使新的召回模式/上限立即生效

        recall 每次从 self._config 读取参数，引用替换是原子的；
        recall_cache_max_items 变更后会在下次写入缓存时通过 _evict_recall_cache 生效。
        """
        self._config = config
        self._logger.info(
            "ActiveMemory 召回配置已热更新",
            recall_mode=config.recall_mode.value,
            max_recall_items=config.max_recall_items,
        )

    async def recall(
        self,
        session_id: str,
        current_message: str,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        """主动召回记忆

        在每轮对话前调用，检索与当前消息相关的历史记忆
        """
        if not self._config.enabled:
            return {"memories": [], "context_text": ""}

        self._stats["total_recalls"] += 1

        # 使用确定性哈希（sha256）作为缓存键：
        # 内置 hash() 受 PYTHONHASHSEED 影响，跨进程/不同会话不稳定，会导致缓存键失效或碰撞
        message_digest = hashlib.sha256(current_message.encode("utf-8")).hexdigest()[:16]
        cache_key = f"{session_id}:{message_digest}"
        if cache_key in self._recall_cache:
            self._stats["cache_hits"] += 1
            # 命中后移动到末尾，标记为最近访问（LRU）
            cached = self._recall_cache.pop(cache_key)
            self._recall_cache[cache_key] = cached
            return {
                "memories": [m.model_dump() for m in cached],
                "context_text": self._format_context(cached),
            }

        # O5 可观测性：记忆召回调用计数（缓存未命中路径）
        increment_memory_recall_counter()

        try:
            recalled_items: list[MemoryItem] = []
            if self._config.recall_mode == RecallMode.RECENT:
                recalled_items = await self._recall_recent(session_id)
            elif self._config.recall_mode == RecallMode.RELEVANT:
                recalled_items = await self._recall_relevant(session_id, current_message)
            elif self._config.recall_mode == RecallMode.FULL:
                recent = await self._recall_recent(session_id)
                relevant = await self._recall_relevant(session_id, current_message)
                seen_ids = {m.id for m in recent}
                for m in relevant:
                    if m.id not in seen_ids:
                        recent.append(m)
                recalled_items = recent

            recalled_items = recalled_items[:self._config.max_recall_items]
            self._recall_cache[cache_key] = recalled_items
            self._evict_recall_cache()
            self._stats["items_recalled"] += len(recalled_items)

            context_text = self._format_context(recalled_items)

            self._logger.debug(
                "主动记忆召回",
                session_id=session_id,
                mode=self._config.recall_mode.value,
                items_count=len(recalled_items),
            )

            return {
                "memories": [m.model_dump() for m in recalled_items],
                "context_text": context_text,
            }
        except Exception as e:
            # O5 残留：召回异常量化上报，并降级返回空结果避免阻断对话
            self._logger.error(
                "主动记忆召回失败，降级为空结果",
                session_id=session_id,
                error=str(e),
            )
            increment_memory_recall_error_counter()
            return {"memories": [], "context_text": ""}

    async def store_conversation_turn(
        self,
        session_id: str,
        user_message: str,
        assistant_message: str,
        user_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """自动存储对话轮次到记忆

        在每轮对话结束后调用，将关键信息存入记忆系统。
        返回本轮次编号 turn（用于崩溃快照与消息级倒带）。
        """
        if not self._config.auto_store:
            return -1

        # 会话回合编号自增（崩溃后可据此倒带/分支）
        self._session_turns[session_id] = self._session_turns.get(session_id, 0) + 1
        turn = self._session_turns[session_id]

        item = MemoryItem(
            content=f"用户: {user_message}\n助手: {assistant_message}",
            memory_type=MemoryType.EPISODIC,
            metadata={
                "session_id": session_id,
                "user_id": user_id,
                "turn": turn,
                "timestamp": time.time(),
                **(metadata or {}),
            },
        )
        await self._memory_manager.store(item)
        self._stats["items_stored"] += 1
        self._logger.debug(
            "对话轮次已存储",
            session_id=session_id,
            memory_type="episodic",
            turn=turn,
        )
        return turn

    async def store_key_fact(
        self,
        session_id: str,
        fact: str,
        user_id: str | None = None,
    ) -> None:
        """存储关键事实到语义记忆"""
        item = MemoryItem(
            content=fact,
            memory_type=MemoryType.SEMANTIC,
            metadata={
                "session_id": session_id,
                "user_id": user_id,
                "type": "key_fact",
            },
        )
        await self._memory_manager.store(item)
        self._stats["items_stored"] += 1

    def get_stats(self) -> dict[str, Any]:
        """获取记忆引擎统计信息"""
        return dict(self._stats)

    async def snapshot_session(self, session_id: str) -> dict[str, Any]:
        """崩溃可恢复快照（OpenClaw v2026.8.1-beta.2 状态隔离 + 快照特性）

        导出该会话当前全部记忆条目为可序列化快照，可持久化到 SQLite/Redis
        检查点，进程崩溃后据此重建记忆状态。
        """
        items: list[MemoryItem] = await self._retrieve_session_all(session_id)
        snapshot = {
            "session_id": session_id,
            "turn": self._session_turns.get(session_id, 0),
            "snapshot_at": time.time(),
            "items": [m.model_dump() for m in items],
        }
        self._logger.info(
            "记忆会话快照已生成",
            session_id=session_id,
            item_count=len(items),
            turn=snapshot["turn"],
        )
        return snapshot

    async def rewind_session(self, session_id: str, to_turn: int) -> int:
        """消息级倒带（OpenClaw v2026.8.1-beta.2 会话回退与分支特性）

        回退到指定回合：删除 turn > to_turn 的记忆条目，使会话"回到"该回合状态。
        返回倒带后剩余的有效回合数。语义上保持记忆一致性（不会残留未来回合碎片）。
        """
        all_items = await self._retrieve_session_all(session_id)
        removed = 0
        kept_turns = set()
        for item in all_items:
            item_turn = item.metadata.get("turn", 0)
            if item_turn > to_turn:
                try:
                    if await self._memory_manager.delete(item.id):
                        removed += 1
                except Exception as e:  # noqa: BLE001
                    self._logger.warning(
                        "倒带删除记忆条目失败", item_id=item.id, error=str(e)
                    )
            else:
                kept_turns.add(item_turn)

        # 重置回合计数器，避免 future 回合编号冲突
        self._session_turns[session_id] = max(kept_turns) if kept_turns else 0
        self.clear_cache(session_id)
        self._logger.info(
            "记忆会话已倒带",
            session_id=session_id,
            target_turn=to_turn,
            removed_items=removed,
            current_turn=self._session_turns[session_id],
        )
        return self._session_turns[session_id]

    async def _retrieve_session_all(self, session_id: str) -> list[MemoryItem]:
        """检索会话下全部记忆条目（跨记忆层，按 session_id 过滤）"""
        items = await self._memory_manager.list_by_session(session_id)
        items.sort(key=lambda x: x.metadata.get("turn", 0))
        return items

    def _evict_recall_cache(self) -> None:
        """当召回缓存条目超过上限时，按 LRU 淘汰最久未访问的缓存项"""
        max_items = self._config.recall_cache_max_items
        while len(self._recall_cache) > max_items:
            old_key, _ = self._recall_cache.popitem(last=False)
            self._logger.debug("召回缓存达到上限，淘汰最久缓存项", cache_key=old_key)

    def clear_cache(self, session_id: str | None = None) -> None:
        """清除召回缓存"""
        if session_id:
            self._recall_cache = OrderedDict(
                (k, v) for k, v in self._recall_cache.items()
                if not k.startswith(session_id)
            )
        else:
            self._recall_cache.clear()

    async def _recall_recent(self, session_id: str) -> list[MemoryItem]:
        """召回最近记忆"""
        try:
            items = await self._memory_manager.retrieve(
                query=f"session:{session_id}",
                top_k=self._config.max_recall_items,
            )
            return items
        except Exception as e:
            self._logger.warning("召回最近记忆失败", error=str(e))
            return []

    async def _recall_relevant(self, session_id: str, query: str) -> list[MemoryItem]:
        """召回相关记忆"""
        try:
            items = await self._memory_manager.retrieve(
                query=query,
                top_k=self._config.max_recall_items,
            )
            return items
        except Exception as e:
            self._logger.warning("召回相关记忆失败", error=str(e))
            return []

    def _format_context(self, items: list[MemoryItem]) -> str:
        """将记忆条目格式化为上下文文本"""
        if not items:
            return ""

        if self._config.prompt_style == "minimal":
            parts = [f"- {item.content[:100]}" for item in items]
            return "\n".join(parts)

        elif self._config.prompt_style == "detailed":
            parts = []
            for item in items:
                meta_str = ", ".join(
                    f"{k}={v}" for k, v in item.metadata.items() if k in ("type", "timestamp")
                )
                parts.append(f"[{item.memory_type.value}|{meta_str}] {item.content}")
            return "\n".join(parts)

        else:  # balanced
            parts = []
            for item in items:
                content = item.content[:200]
                if len(item.content) > 200:
                    content += "..."
                parts.append(f"- ({item.memory_type.value}) {content}")
            return "\n".join(parts)
