import pytest

from agent_infra_infrastructure.models import (
    ComputeConfig,
    InfrastructureConfig,
    LLMProviderConfig,
    LLMRouterConfig,
    StorageConfig,
    VectorDBConfig,
)


def test_llm_provider_config_creation():
    config = LLMProviderConfig(
        provider_name="openai",
        model_name="gpt-4",
        api_key="test-key",
        base_url="https://api.openai.com/v1",
    )
    assert config.provider_name == "openai"
    assert config.model_name == "gpt-4"
    assert config.api_key == "test-key"
    assert config.base_url == "https://api.openai.com/v1"
    assert config.temperature == 0.7
    assert config.max_tokens == 2048
    assert config.metadata == {}


def test_llm_provider_config_with_metadata():
    config = LLMProviderConfig(
        provider_name="anthropic",
        model_name="claude-3",
        metadata={"type": "anthropic", "dimension": 1024},
    )
    assert config.metadata["type"] == "anthropic"
    assert config.metadata["dimension"] == 1024


def test_llm_router_config_creation():
    provider = LLMProviderConfig(provider_name="openai", model_name="gpt-4")
    config = LLMRouterConfig(
        default_provider="openai",
        providers=[provider],
        fallback_provider="anthropic",
        routing_strategy="round_robin",
    )
    assert config.default_provider == "openai"
    assert len(config.providers) == 1
    assert config.fallback_provider == "anthropic"
    assert config.routing_strategy == "round_robin"


def test_llm_router_config_strategies():
    for strategy in ["round_robin", "priority", "least_latency"]:
        config = LLMRouterConfig(
            default_provider="openai",
            routing_strategy=strategy,
        )
        assert config.routing_strategy == strategy


def test_vector_db_config_defaults():
    config = VectorDBConfig()
    assert config.backend == "memory"
    assert config.connection_url is None
    assert config.collection_name == "default"
    assert config.dimension == 1536
    assert config.metadata == {}


def test_vector_db_config_qdrant():
    config = VectorDBConfig(
        backend="qdrant",
        connection_url="http://localhost:6333",
        collection_name="my_collection",
        dimension=768,
    )
    assert config.backend == "qdrant"
    assert config.connection_url == "http://localhost:6333"
    assert config.dimension == 768


def test_storage_config_defaults():
    config = StorageConfig()
    assert config.postgres_url is None
    assert config.redis_url is None
    assert config.redis_ttl == 3600
    assert config.metadata == {}


def test_storage_config_with_urls():
    config = StorageConfig(
        postgres_url="postgresql://user:pass@localhost:5432/db",
        redis_url="redis://localhost:6379",
        redis_ttl=7200,
    )
    assert config.postgres_url == "postgresql://user:pass@localhost:5432/db"
    assert config.redis_url == "redis://localhost:6379"
    assert config.redis_ttl == 7200


def test_compute_config_defaults():
    config = ComputeConfig()
    assert config.backend == "local"
    assert config.docker_image is None
    assert config.cpu_limit == 1.0
    assert config.memory_limit == "512m"
    assert config.timeout == 60
    assert config.metadata == {}


def test_compute_config_docker():
    config = ComputeConfig(
        backend="docker",
        docker_image="python:3.10-slim",
        cpu_limit=2.0,
        memory_limit="1g",
        timeout=120,
    )
    assert config.backend == "docker"
    assert config.docker_image == "python:3.10-slim"
    assert config.cpu_limit == 2.0
    assert config.memory_limit == "1g"
    assert config.timeout == 120


def test_infrastructure_config_full():
    llm_config = LLMRouterConfig(
        default_provider="openai",
        providers=[
            LLMProviderConfig(provider_name="openai", model_name="gpt-4"),
        ],
    )
    config = InfrastructureConfig(
        llm=llm_config,
        vector_db=VectorDBConfig(backend="memory"),
        storage=StorageConfig(),
        compute=ComputeConfig(backend="local"),
    )
    assert config.llm.default_provider == "openai"
    assert config.vector_db.backend == "memory"
    assert config.storage.redis_ttl == 3600
    assert config.compute.backend == "local"


def test_infrastructure_config_defaults():
    llm_config = LLMRouterConfig(default_provider="openai")
    config = InfrastructureConfig(llm=llm_config)
    assert config.vector_db.backend == "memory"
    assert config.storage.redis_ttl == 3600
    assert config.compute.backend == "local"


def test_vector_db_config_backends():
    for backend in ["memory", "qdrant", "milvus", "elasticsearch"]:
        config = VectorDBConfig(backend=backend)
        assert config.backend == backend


def test_compute_config_backends():
    for backend in ["docker", "local"]:
        config = ComputeConfig(backend=backend)
        assert config.backend == backend
