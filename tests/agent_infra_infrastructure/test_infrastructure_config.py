import pytest

from agent_infra_infrastructure.config import InfrastructureSettings
from agent_infra_infrastructure.models import (
    ComputeConfig,
    InfrastructureConfig,
    LLMProviderConfig,
    LLMRouterConfig,
    StorageConfig,
    VectorDBConfig,
)
from agent_infra_infrastructure.llm import LLMRouter, BaseLLMProvider
from agent_infra_infrastructure.vector_db import InMemoryVectorStore, SearchResult
from agent_infra_infrastructure.storage import StorageManager
from agent_infra_infrastructure.compute import QuotaManager, ResourceQuota


def test_infrastructure_settings_defaults():
    settings = InfrastructureSettings()
    assert settings.LLM_DEFAULT_PROVIDER == "openai"
    assert settings.LLM_ROUTING_STRATEGY == "round_robin"
    assert settings.LLM_FALLBACK_PROVIDER is None
    assert settings.VECTOR_DB_BACKEND == "memory"
    assert settings.VECTOR_DB_DIMENSION == 1536
    assert settings.POSTGRES_URL is None
    assert settings.REDIS_URL is None
    assert settings.REDIS_TTL == 3600
    assert settings.COMPUTE_BACKEND == "local"
    assert settings.COMPUTE_TIMEOUT == 60
    assert settings.LOG_LEVEL == "INFO"


def test_infrastructure_settings_env_vars(monkeypatch):
    monkeypatch.setenv("INFRA_LLM_DEFAULT_PROVIDER", "anthropic")
    monkeypatch.setenv("INFRA_LLM_ROUTING_STRATEGY", "priority")
    monkeypatch.setenv("INFRA_VECTOR_DB_BACKEND", "qdrant")
    monkeypatch.setenv("INFRA_COMPUTE_BACKEND", "docker")
    monkeypatch.setenv("INFRA_LOG_LEVEL", "DEBUG")

    settings = InfrastructureSettings()
    assert settings.LLM_DEFAULT_PROVIDER == "anthropic"
    assert settings.LLM_ROUTING_STRATEGY == "priority"
    assert settings.VECTOR_DB_BACKEND == "qdrant"
    assert settings.COMPUTE_BACKEND == "docker"
    assert settings.LOG_LEVEL == "DEBUG"


def test_infrastructure_settings_to_config():
    settings = InfrastructureSettings()
    llm_config = LLMRouterConfig(
        default_provider=settings.LLM_DEFAULT_PROVIDER,
        routing_strategy=settings.LLM_ROUTING_STRATEGY,
    )
    vector_db_config = VectorDBConfig(
        backend=settings.VECTOR_DB_BACKEND,
        dimension=settings.VECTOR_DB_DIMENSION,
    )
    storage_config = StorageConfig(
        postgres_url=settings.POSTGRES_URL,
        redis_url=settings.REDIS_URL,
        redis_ttl=settings.REDIS_TTL,
    )
    compute_config = ComputeConfig(
        backend=settings.COMPUTE_BACKEND,
        timeout=settings.COMPUTE_TIMEOUT,
    )
    config = InfrastructureConfig(
        llm=llm_config,
        vector_db=vector_db_config,
        storage=storage_config,
        compute=compute_config,
    )
    assert config.llm.default_provider == "openai"
    assert config.vector_db.backend == "memory"
    assert config.storage.redis_ttl == 3600
    assert config.compute.backend == "local"


@pytest.mark.asyncio
async def test_llm_router_with_mock_providers():
    class MockProvider(BaseLLMProvider):
        def __init__(self, name: str, response: str):
            super().__init__(provider_name=name, model_name="mock")
            self._response = response

        async def generate(self, prompt: str, **kwargs):
            return self._response

        async def embed(self, text: str):
            return [0.1] * 1536

    config = LLMRouterConfig(
        default_provider="mock-a",
        providers=[
            LLMProviderConfig(provider_name="mock-a", model_name="mock"),
            LLMProviderConfig(provider_name="mock-b", model_name="mock"),
        ],
        routing_strategy="round_robin",
    )
    router = LLMRouter(config)
    router._providers["mock-a"] = MockProvider("mock-a", "来自 A 的响应")
    router._providers["mock-b"] = MockProvider("mock-b", "来自 B 的响应")

    result_a = await router.generate("测试")
    result_b = await router.generate("测试")
    assert "响应" in result_a
    assert "响应" in result_b


@pytest.mark.asyncio
async def test_llm_router_fallback():
    class FailingProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(provider_name="failing", model_name="mock")

        async def generate(self, prompt: str, **kwargs):
            raise RuntimeError("提供者不可用")

        async def embed(self, text: str):
            raise RuntimeError("提供者不可用")

    class MockProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(provider_name="fallback", model_name="mock")

        async def generate(self, prompt: str, **kwargs):
            return "回退响应"

        async def embed(self, text: str):
            return [0.1] * 1536

    config = LLMRouterConfig(
        default_provider="failing",
        fallback_provider="fallback",
        providers=[
            LLMProviderConfig(provider_name="failing", model_name="mock"),
            LLMProviderConfig(provider_name="fallback", model_name="mock"),
        ],
        routing_strategy="priority",
    )
    router = LLMRouter(config)
    router._providers["failing"] = FailingProvider()
    router._providers["fallback"] = MockProvider()

    result = await router.generate("测试")
    assert result == "回退响应"


@pytest.mark.asyncio
async def test_in_memory_vector_store_upsert():
    store = InMemoryVectorStore(dimension=3)
    await store.upsert("doc1", [1.0, 0.0, 0.0], {"text": "文档1"})
    await store.upsert("doc2", [0.0, 1.0, 0.0], {"text": "文档2"})
    await store.upsert("doc3", [0.0, 0.0, 1.0], {"text": "文档3"})

    results = await store.search([1.0, 0.0, 0.0], top_k=2)
    assert len(results) == 2
    assert results[0].id == "doc1"
    assert results[0].score > 0.9
    assert results[0].metadata["text"] == "文档1"


@pytest.mark.asyncio
async def test_in_memory_vector_store_search():
    store = InMemoryVectorStore(dimension=3)
    await store.upsert("doc1", [1.0, 0.0, 0.0])
    await store.upsert("doc2", [0.9, 0.1, 0.0])
    await store.upsert("doc3", [0.0, 0.0, 1.0])

    results = await store.search([1.0, 0.0, 0.0], top_k=2)
    assert len(results) == 2
    assert results[0].id == "doc1"
    assert results[0].score >= results[1].score


@pytest.mark.asyncio
async def test_in_memory_vector_store_delete():
    store = InMemoryVectorStore(dimension=3)
    await store.upsert("doc1", [1.0, 0.0, 0.0])
    await store.upsert("doc2", [0.0, 1.0, 0.0])

    await store.delete(["doc1"])
    results = await store.search([1.0, 0.0, 0.0], top_k=5)
    assert len(results) == 1
    assert results[0].id == "doc2"


@pytest.mark.asyncio
async def test_in_memory_vector_store_empty_search():
    store = InMemoryVectorStore(dimension=3)
    results = await store.search([1.0, 0.0, 0.0], top_k=5)
    assert results == []


@pytest.mark.asyncio
async def test_storage_manager_no_config():
    config = StorageConfig()
    manager = StorageManager(config)
    await manager.initialize()

    result = await manager.fetch_one("SELECT 1")
    assert result is None

    results = await manager.fetch_all("SELECT 1")
    assert results == []

    cache_val = await manager.cache_get("test_key")
    assert cache_val is None

    await manager.close()


def test_quota_manager():
    manager = QuotaManager()
    default = manager.default_quota
    assert default.cpu_limit == 1.0
    assert default.memory_limit == "512m"
    assert default.timeout == 60


def test_quota_manager_custom():
    custom_quota = ResourceQuota(cpu_limit=2.0, memory_limit="1g", timeout=120)
    manager = QuotaManager(default_quota=custom_quota)
    assert manager.default_quota.cpu_limit == 2.0
    assert manager.default_quota.memory_limit == "1g"
    assert manager.default_quota.timeout == 120


def test_quota_manager_per_sandbox():
    manager = QuotaManager()
    sandbox_quota = ResourceQuota(cpu_limit=4.0, memory_limit="2g", timeout=300)
    manager.set_quota("sandbox-1", sandbox_quota)

    retrieved = manager.get_quota("sandbox-1")
    assert retrieved.cpu_limit == 4.0
    assert retrieved.memory_limit == "2g"
    assert retrieved.timeout == 300

    default = manager.get_quota("unknown-sandbox")
    assert default.cpu_limit == 1.0

    manager.remove_quota("sandbox-1")
    after_remove = manager.get_quota("sandbox-1")
    assert after_remove.cpu_limit == 1.0


def test_quota_manager_list():
    manager = QuotaManager()
    manager.set_quota("s1", ResourceQuota(cpu_limit=1.0))
    manager.set_quota("s2", ResourceQuota(cpu_limit=2.0))
    quotas = manager.list_quotas()
    assert len(quotas) == 2
    assert "s1" in quotas
    assert "s2" in quotas
