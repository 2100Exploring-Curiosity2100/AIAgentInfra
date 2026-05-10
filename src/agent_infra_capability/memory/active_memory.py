"""Active Memory 主动记忆机制

灵感来源：OpenClaw v2026.4.10 Active Memory
核心能力：在每轮对话前主动检索相关记忆，自动注入上下文，而非被动等待查询
"""
import time
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

import structlog

from agent_infra_capability.memory.base import BaseMemory
from agent_infra_capability.memory.manager import MemoryManager
from agent_infra_capability.memory.short_term import ShortTermMemory
from agent_infra_capability.memory.episodic import EpisodicMemory
from agent_infra_capability.memory.semantic import SemanticMemory
from agent_infra_capability.models import MemoryItem, MemoryType

logger = structlog.get_logger(__name__)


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
    ):
        self.enabled = enabled
        self.recall_mode = recall_mode
        self.max_recall_items = max_recall_items
        self.max_summary_chars = max_summary_chars
        self.timeout_ms = timeout_ms
        self.auto_store = auto_store
        self.prompt_style = prompt_style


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
        memory_manager: Optional[MemoryManager] = None,
        config: Optional[ActiveMemoryConfig] = None,
    ):
        self._memory_manager = memory_manager or MemoryManager()
        self._config = config or ActiveMemoryConfig()
        self._recall_cache: Dict[str, List[MemoryItem]] = {}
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

    async def recall(
        self,
        session_id: str,
        current_message: str,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """主动召回记忆

        在每轮对话前调用，检索与当前消息相关的历史记忆
        """
        if not self._config.enabled:
            return {"memories": [], "context_text": ""}

        self._stats["total_recalls"] += 1

        cache_key = f"{session_id}:{hash(current_message)}"
        if cache_key in self._recall_cache:
            self._stats["cache_hits"] += 1
            cached = self._recall_cache[cache_key]
            return {
                "memories": [m.model_dump() for m in cached],
                "context_text": self._format_context(cached),
            }

        recalled_items: List[MemoryItem] = []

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

    async def store_conversation_turn(
        self,
        session_id: str,
        user_message: str,
        assistant_message: str,
        user_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """自动存储对话轮次到记忆

        在每轮对话结束后调用，将关键信息存入记忆系统
        """
        if not self._config.auto_store:
            return

        item = MemoryItem(
            content=f"用户: {user_message}\n助手: {assistant_message}",
            memory_type=MemoryType.EPISODIC,
            metadata={
                "session_id": session_id,
                "user_id": user_id,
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
        )

    async def store_key_fact(
        self,
        session_id: str,
        fact: str,
        user_id: Optional[str] = None,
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

    def get_stats(self) -> Dict[str, Any]:
        """获取记忆引擎统计信息"""
        return dict(self._stats)

    def clear_cache(self, session_id: Optional[str] = None) -> None:
        """清除召回缓存"""
        if session_id:
            self._recall_cache = {
                k: v for k, v in self._recall_cache.items()
                if not k.startswith(session_id)
            }
        else:
            self._recall_cache.clear()

    async def _recall_recent(self, session_id: str) -> List[MemoryItem]:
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

    async def _recall_relevant(self, session_id: str, query: str) -> List[MemoryItem]:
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

    def _format_context(self, items: List[MemoryItem]) -> str:
        """将记忆条目格式化为上下文文本"""
        if not items:
            return ""

        if self._config.prompt_style == "minimal":
            parts = [f"- {item.content[:100]}" for item in items]
            return "\n".join(parts)

        elif self._config.prompt_style == "detailed":
            parts = []
            for item in items:
                meta_str = ", ".join(f"{k}={v}" for k, v in item.metadata.items() if k in ("type", "timestamp"))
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
