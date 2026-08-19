"""SemanticMemory LRU 淘汰单测（O10 核心单测）。"""

from agent_infra_capability.memory.semantic import SemanticMemory, DEFAULT_SEMANTIC_MAX_ITEMS
from agent_infra_capability.models import MemoryItem, MemoryType


def _make_item(idx: int) -> MemoryItem:
    return MemoryItem(
        id=f"k{idx}",
        session_id="s",
        content=f"content-{idx}",
        memory_type=MemoryType.SEMANTIC,
        metadata={"session_id": "s"},
    )


async def test_lru_respects_max_items():
    """存储数量超过上限时，最久未写入的条目应先被淘汰"""
    sm = SemanticMemory(max_items=3)
    for i in range(10):
        await sm.store(f"k{i}", _make_item(i))
    keys = list(sm._store.keys())
    assert len(keys) == 3
    assert keys == ["k7", "k8", "k9"]


async def test_lru_access_moves_to_end():
    """已存在的 key 重新写入会刷新其 LRU 位置，避免被误淘汰"""
    sm = SemanticMemory(max_items=3)
    for i in range(3):
        await sm.store(f"k{i}", _make_item(i))
    # 重新写入 k0，使其变为最近访问
    await sm.store("k0", _make_item(0))
    # 再写入一个新 key 触发淘汰，此时最久未访问的是 k1
    await sm.store("k_new", _make_item(99))
    keys = list(sm._store.keys())
    assert "k0" in keys  # k0 被刷新，未被淘汰
    assert "k1" not in keys  # k1 是最久未访问，被淘汰
    assert len(keys) == 3


def test_default_max_items_positive():
    assert DEFAULT_SEMANTIC_MAX_ITEMS > 0
