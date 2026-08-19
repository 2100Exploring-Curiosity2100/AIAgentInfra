
import structlog

from agent_infra_infrastructure.utils.retry import async_retry
from agent_infra_orchestration.observability.metrics import increment_memory_store_counter
from ..models import MemoryItem, MemoryType
from .base import BaseMemory
from .episodic import EpisodicMemory
from .semantic import SemanticMemory
from .short_term import ShortTermMemory

logger = structlog.get_logger(__name__)


class MemoryManager:
    """记忆管理器，编排三层记忆系统，自动路由到合适的记忆层"""

    def __init__(
        self,
        short_term_max_items: int = 1000,
        episodic_ttl: int = 3600,
        semantic_top_k: int = 5,
        redis_url: str | None = None,
        vector_store_url: str | None = None,
    ):
        self._short_term = ShortTermMemory(max_items=short_term_max_items)
        self._episodic = EpisodicMemory(ttl=episodic_ttl, redis_url=redis_url)
        self._semantic = SemanticMemory(top_k=semantic_top_k, vector_store_url=vector_store_url)
        self._layers: dict[MemoryType, BaseMemory] = {
            MemoryType.SHORT_TERM: self._short_term,
            MemoryType.EPISODIC: self._episodic,
            MemoryType.SEMANTIC: self._semantic,
        }
        # O11 优化：会话索引 session_id -> 该会话下的 item_id 集合，
        # 用于 list_by_session 直接定位条目，避免跨层全量 list_all 扫描。
        self._session_index: dict[str, set[str]] = {}
        logger.info(
            "记忆管理器初始化完成",
            short_term_max_items=short_term_max_items,
            episodic_ttl=episodic_ttl,
        )

    @async_retry(
        max_attempts=3,
        base_delay=0.2,
        max_delay=2.0,
        retry_on=(OSError, RuntimeError, ConnectionError),
    )
    async def store(self, item: MemoryItem) -> None:
        """存储记忆条目，根据memory_type自动路由到对应记忆层

        对持久化层（Redis/Episodic 等）可能的瞬时故障增加指数退避重试（O6）。
        """
        layer = self._layers.get(item.memory_type)
        if layer is None:
            logger.error("未知的记忆类型", memory_type=item.memory_type)
            raise ValueError(f"未知的记忆类型: {item.memory_type}")
        await layer.store(key=item.id, item=item)
        # O11 维护会话索引（用于 list_by_session 快速定位）
        sid = item.metadata.get("session_id")
        if sid:
            self._session_index.setdefault(sid, set()).add(item.id)
        # O5 可观测性：记忆存储计数
        increment_memory_store_counter()
        logger.debug("记忆存储成功", item_id=item.id, memory_type=item.memory_type.value)

    async def retrieve(self, query: str, top_k: int = 5) -> list[MemoryItem]:
        """从所有记忆层检索，合并结果（按 item.id 去重，避免跨层重复）"""
        seen: set[str] = set()
        deduped: list[MemoryItem] = []
        all_results: list[MemoryItem] = []
        for memory_type, layer in self._layers.items():
            try:
                results = await layer.search(query, top_k=top_k)
                all_results.extend(results)
            except Exception as e:
                logger.warning("记忆层检索失败", memory_type=memory_type.value, error=str(e))

        all_results.sort(key=lambda x: x.timestamp, reverse=True)
        for item in all_results:
            if item.id in seen:
                continue
            seen.add(item.id)
            deduped.append(item)
        return deduped[:top_k]

    async def get_context(self, session_id: str) -> dict[str, list[MemoryItem]]:
        """根据会话ID构建完整上下文，从所有记忆层获取"""
        context: dict[str, list[MemoryItem]] = {}
        for memory_type, layer in self._layers.items():
            try:
                results = await layer.search(session_id, top_k=10)
                context[memory_type.value] = results
            except Exception as e:
                logger.warning("获取上下文失败", memory_type=memory_type.value, error=str(e))
                context[memory_type.value] = []
        return context

    async def list_by_session(self, session_id: str) -> list[MemoryItem]:
        """列出指定会话的全部记忆条目（跨层聚合，用于快照/倒带）

        按 item.id 去重，避免同一条目在多层（如短期 + 情景）重复出现。
        O11 优化：优先利用会话索引定位该会话的条目 ID，逐层用 get_many
        精确获取（O(1)），避免每层全量 list_all 扫描。
        """
        item_ids = self._session_index.get(session_id)
        if item_ids is None:
            return []

        seen: set[str] = set()
        items: list[MemoryItem] = []
        for memory_type, layer in self._layers.items():
            try:
                # get_many 由各层实现：具体层（短期/语义）基于 dict O(1) 取，
                # 其余层回退到 list_all 过滤，避免全量扫描会话无关数据。
                layer_items = await layer.get_many(list(item_ids))
                for it in layer_items:
                    if it.id not in seen:
                        seen.add(it.id)
                        items.append(it)
            except Exception as e:
                logger.warning("记忆层列出失败", memory_type=memory_type.value, error=str(e))
        return items

    async def delete(self, item_id: str) -> bool:
        """按记忆条目ID删除（用于会话倒带/分支）；遍历各记忆层尝试删除"""
        deleted = False
        for memory_type, layer in self._layers.items():
            try:
                if await layer.delete(item_id):
                    deleted = True
            except Exception as e:
                logger.warning("记忆层删除失败", memory_type=memory_type.value, error=str(e))
        # O11 同步维护会话索引
        for sid, ids in self._session_index.items():
            ids.discard(item_id)
        return deleted

    async def clear_all(self) -> None:
        """清空所有记忆层"""
        for memory_type, layer in self._layers.items():
            try:
                await layer.clear()
            except Exception as e:
                logger.warning("清空记忆层失败", memory_type=memory_type.value, error=str(e))
        # O11 清空会话索引
        self._session_index.clear()

    @property
    def short_term(self) -> ShortTermMemory:
        """获取短期记忆实例"""
        return self._short_term

    @property
    def episodic(self) -> EpisodicMemory:
        """获取情景记忆实例"""
        return self._episodic

    @property
    def semantic(self) -> SemanticMemory:
        """获取语义记忆实例"""
        return self._semantic
