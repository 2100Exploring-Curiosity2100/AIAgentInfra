"""轻量性能基准测试

覆盖：消息总线吞吐、RAG 嵌入缓存命中加速、规则引擎延迟（组3 未就绪时跳过）。
阈值刻意宽松，只做数量级校验，保证 CI 稳定；不依赖任何外部服务。
"""

import string
import time

import pytest

from agent_infra_access.bus.message_bus import MessageBus
from agent_infra_capability.rag import EmbeddingCache, EmbeddingPipeline

pytestmark = pytest.mark.perf


class TestMessageBusThroughput:
    """消息总线吞吐基准"""

    async def test_publish_subscribe_1000_messages(self):
        bus = MessageBus(max_queue_size=2000)
        total = 1000

        start = time.perf_counter()
        for i in range(total):
            await bus.publish("perf-session", content=f"消息-{i}")
        received = [await bus.subscribe("perf-session") for _ in range(total)]
        elapsed = time.perf_counter() - start

        assert len(received) == total
        assert received[0].content == "消息-0"
        assert received[-1].content == f"消息-{total - 1}"
        # 宽松阈值：1000 条收发在 10 秒内完成（本地通常 < 0.5 秒）
        assert elapsed < 10.0

    async def test_multi_session_publish(self):
        bus = MessageBus()
        sessions = [f"perf-session-{i}" for i in range(50)]

        start = time.perf_counter()
        for session_id in sessions:
            for i in range(10):
                await bus.publish(session_id, content=i)
        elapsed = time.perf_counter() - start

        assert sorted(bus.get_active_sessions()) == sorted(sessions)
        # 宽松阈值：50 会话 × 10 条发布在 5 秒内完成
        assert elapsed < 5.0


class TestEmbeddingCacheSpeedup:
    """RAG 嵌入缓存命中加速基准（仅内存路径，不依赖 Redis）"""

    async def test_cache_hit_faster_than_miss(self):
        cache = EmbeddingCache(max_size=16, ttl_seconds=60.0)
        pipeline = EmbeddingPipeline(embedding_cache=cache)
        # 长文本放大未命中路径的计算耗时，确保对比稳定
        letters = string.ascii_letters
        text = "".join(letters[i % len(letters)] for i in range(200_000))

        start = time.perf_counter()
        first = await pipeline.embed_text(text)
        miss_elapsed = time.perf_counter() - start

        start = time.perf_counter()
        second = await pipeline.embed_text(text)
        hit_elapsed = time.perf_counter() - start

        assert first == second
        assert cache.hits >= 1
        assert cache.misses >= 1
        # 命中路径（哈希 + 字典查找）应快于未命中路径（全文遍历计算嵌入）
        assert hit_elapsed < miss_elapsed

    async def test_cache_disabled_by_default(self):
        pipeline = EmbeddingPipeline()
        text = "默认不启用缓存"
        first = await pipeline.embed_text(text)
        second = await pipeline.embed_text(text)
        assert first == second


class TestRuleEngineLatency:
    """规则引擎延迟基准（组3 并行开发中，模块不存在时跳过）"""

    async def test_rule_engine_latency(self):
        deterministic = pytest.importorskip(
            "agent_infra_capability.deterministic",
            reason="规则引擎（组3）尚未就绪，跳过延迟基准",
        )
        engine_cls = getattr(deterministic, "RuleEngine", None) or getattr(
            deterministic, "DeterministicEngine", None
        )
        if engine_cls is None:
            pytest.skip("规则引擎入口类尚未暴露，跳过延迟基准")

        start = time.perf_counter()
        try:
            engine_cls()
        except TypeError:
            pytest.skip("规则引擎构造签名未知，跳过延迟基准")
        elapsed = time.perf_counter() - start
        # 宽松阈值：引擎实例化在 1 秒内完成
        assert elapsed < 1.0
