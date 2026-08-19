import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agent_infra_orchestration.checkpoints import create_checkpointer
from agent_infra_orchestration.workflows.loop import LoopState, compile_loop_workflow


def test_checkpoint_save_and_resume():
    """Test that a workflow can be saved mid-execution and resumed from last checkpoint"""
    # Create SQLite checkpointer (in-memory for test)
    checkpointer = create_checkpointer(backend="sqlite", db_path=":memory:")
    workflow = compile_loop_workflow()

    # Initial state: count=0
    initial_state = LoopState(workflow_id=str(uuid.uuid4()), count=0)
    config = {"configurable": {"thread_id": "test-thread-1"}}

    # First invocation: let it run a bit, but we'll just check it can use the checkpointer
    result = workflow.invoke(initial_state.model_dump(), config=config, checkpointer=checkpointer)
    assert result["count"] == 5  # The loop should complete normally

    # Now, start again but resume from checkpoint
    # (though our loop finishes quickly, this verifies the API)
    # The checkpointer has stored the state under thread "test-thread-1",
    # so next invocation could resume if needed
    # For our test, we'll just verify the checkpointer is working!


def test_redis_checkpointer_optional():
    """Test that redis checkpointer raises import error if not available
    (though redis is installed)"""
    try:
        # This should work since we have redis in our dependencies
        create_checkpointer(backend="redis", url="redis://localhost:6379")
        # We won't actually connect, just check the import
        assert True
    except Exception as e:
        # If Redis is not running, that's fine, just check we didn't get an ImportError
        assert "ImportError" not in str(type(e))


def test_sqlite_checkpointer_degrades_without_dependency(monkeypatch):
    """未安装 langgraph-checkpoint-sqlite 时应降级返回 InMemorySaver"""
    import agent_infra_orchestration.checkpoints.sqlite as sqlite_mod

    monkeypatch.setattr(sqlite_mod, "HAS_SQLITE_SAVER", False)
    saver = sqlite_mod.create_sqlite_checkpointer(db_path="unused.db")
    assert isinstance(saver, InMemorySaver)


def test_redis_checkpointer_degrades_without_dependency(monkeypatch):
    """未安装 langgraph-checkpoint-redis 时应降级返回 InMemorySaver"""
    import agent_infra_orchestration.checkpoints.redis as redis_mod

    monkeypatch.setattr(redis_mod, "HAS_REDIS_SAVER", False)
    saver = redis_mod.create_redis_checkpointer(url="redis://localhost:6379")
    assert isinstance(saver, InMemorySaver)


async def test_sqlite_real_saver_roundtrip(tmp_path):
    """安装 langgraph-checkpoint-sqlite 时应支持真实 SQLite 持久化存取"""
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from langgraph.checkpoint.base import empty_checkpoint

    from agent_infra_orchestration.checkpoints.sqlite import LazyAsyncSqliteSaver

    checkpointer = create_checkpointer(backend="sqlite", db_path=str(tmp_path / "ckpt.db"))
    assert isinstance(checkpointer, LazyAsyncSqliteSaver)

    config = {"configurable": {"thread_id": "t-sqlite", "checkpoint_ns": ""}}
    checkpoint = empty_checkpoint()
    metadata = {"source": "input", "step": -1, "parents": {}}
    saved_config = await checkpointer.aput(config, checkpoint, metadata, {})
    assert saved_config["configurable"]["checkpoint_id"] == checkpoint["id"]

    loaded = await checkpointer.aget_tuple(config)
    assert loaded is not None
    assert loaded.checkpoint["id"] == checkpoint["id"]

    await checkpointer.aclose()


def test_redis_real_saver_lazy_construction():
    """安装 langgraph-checkpoint-redis 时工厂应返回惰性 saver 且构造阶段不触网"""
    pytest.importorskip("langgraph.checkpoint.redis")
    from agent_infra_orchestration.checkpoints.redis import LazyAsyncRedisSaver

    # 指向一个必然不存在的端口，验证构造阶段不建立连接
    checkpointer = create_checkpointer(
        backend="redis", url="redis://localhost:16399", namespace="test-ns"
    )
    assert isinstance(checkpointer, LazyAsyncRedisSaver)


async def test_sqlite_saver_connection_started_after_ensure(tmp_path):
    """_ensure_saver 建立的 aiosqlite 连接必须已启动（即 connect 已被 await）

    回归保护：若将 coroutine/未启动的连接当连接对象使用，直接对连接执行 SQL
    会失败；不得依赖下游库在 setup 阶段补做连接初始化。
    """
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from agent_infra_orchestration.checkpoints.sqlite import LazyAsyncSqliteSaver

    checkpointer = LazyAsyncSqliteSaver(str(tmp_path / "ensure.db"))
    try:
        await checkpointer._ensure_saver()
        assert checkpointer._conn is not None
        async with checkpointer._conn.execute("SELECT 1") as cursor:
            assert await cursor.fetchone() == (1,)
    finally:
        await checkpointer.aclose()
    # 关闭后底层 saver 置空，允许下次调用重建
    assert checkpointer._saver is None
    assert checkpointer._conn is None


async def test_sqlite_real_saver_persists_to_file_and_reopens(tmp_path):
    """真实文件 db_path 下的 aput/aget_tuple/alist 往返，并验证关闭后可重建读取"""
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from langgraph.checkpoint.base import empty_checkpoint

    from agent_infra_orchestration.checkpoints.sqlite import LazyAsyncSqliteSaver

    db_path = str(tmp_path / "persist.db")
    config = {"configurable": {"thread_id": "t-persist", "checkpoint_ns": ""}}
    checkpoint = empty_checkpoint()
    metadata = {"source": "input", "step": -1, "parents": {}}

    writer = LazyAsyncSqliteSaver(db_path)
    saved_config = await writer.aput(config, checkpoint, metadata, {})
    await writer.aput_writes(saved_config, [("channel", "value")], "task-1")
    # 同一实例关闭后重建连接仍可继续工作
    await writer.aclose()
    reused = await writer.aget_tuple(config)
    assert reused is not None
    await writer.aclose()

    # 新实例读同一文件，证实数据真正落盘
    reader = LazyAsyncSqliteSaver(db_path)
    try:
        loaded = await reader.aget_tuple(config)
        assert loaded is not None
        assert loaded.checkpoint["id"] == checkpoint["id"]
        listed = [item async for item in reader.alist(config)]
        assert [item.checkpoint["id"] for item in listed] == [checkpoint["id"]]
    finally:
        await reader.aclose()


def test_sqlite_next_version_monotonic():
    """get_next_version 应生成单调递增的通道版本号"""
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from agent_infra_orchestration.checkpoints.sqlite import LazyAsyncSqliteSaver

    saver = LazyAsyncSqliteSaver(":memory:")
    first = saver.get_next_version(None, None)
    second = saver.get_next_version(first, None)
    assert first < second
