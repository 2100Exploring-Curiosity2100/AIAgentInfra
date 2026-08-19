"""MemoryManager 跨层去重与会话索引单测（O10 / O11 / B13 核心单测）。"""

from agent_infra_capability.memory.manager import MemoryManager
from agent_infra_capability.models import MemoryItem, MemoryType


def _make_item(item_id: str, session_id: str, mtype: MemoryType) -> MemoryItem:
    return MemoryItem(
        id=item_id,
        session_id=session_id,
        content=f"content-{item_id}",
        memory_type=mtype,
        metadata={"session_id": session_id},
    )


async def test_list_by_session_returns_only_session_items():
    """list_by_session 应只返回指定会话的条目（O11 会话索引）"""
    mgr = MemoryManager()
    await mgr.store(_make_item("a1", "sess-A", MemoryType.SHORT_TERM))
    await mgr.store(_make_item("a2", "sess-A", MemoryType.EPISODIC))
    await mgr.store(_make_item("b1", "sess-B", MemoryType.SHORT_TERM))

    items_a = await mgr.list_by_session("sess-A")
    ids = {it.id for it in items_a}
    assert ids == {"a1", "a2"}
    assert "b1" not in ids


async def test_session_index_updated_on_delete():
    """删除条目后，会话索引应同步移除该 id（O11）"""
    mgr = MemoryManager()
    await mgr.store(_make_item("a1", "sess-A", MemoryType.SHORT_TERM))
    assert "sess-A" in mgr._session_index
    await mgr.delete("a1")
    assert "a1" not in mgr._session_index.get("sess-A", set())


async def test_store_same_id_not_duplicated_in_session():
    """同一 id 重复存储不应在会话列表中重复出现（跨层/重复去重 B13）"""
    mgr = MemoryManager()
    await mgr.store(_make_item("dup", "sess-A", MemoryType.SHORT_TERM))
    await mgr.store(_make_item("dup", "sess-A", MemoryType.SHORT_TERM))
    items = await mgr.list_by_session("sess-A")
    assert len(items) == 1
    assert items[0].id == "dup"
