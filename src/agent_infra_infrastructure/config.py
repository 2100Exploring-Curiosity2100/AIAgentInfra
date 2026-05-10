from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class InfrastructureSettings(BaseSettings):
    """基础设施层配置，从环境变量加载，使用 INFRA_ 前缀"""

    model_config = SettingsConfigDict(
        env_prefix="INFRA_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    LLM_DEFAULT_PROVIDER: str = "openai"
    LLM_ROUTING_STRATEGY: str = "round_robin"
    LLM_FALLBACK_PROVIDER: Optional[str] = None
    LLM_OPENAI_API_KEY: Optional[str] = None
    LLM_OPENAI_BASE_URL: Optional[str] = None
    LLM_OPENAI_MODEL: str = "gpt-4"
    LLM_ANTHROPIC_API_KEY: Optional[str] = None
    LLM_ANTHROPIC_MODEL: str = "claude-3-sonnet-20240229"
    LLM_LOCAL_BASE_URL: Optional[str] = None
    LLM_LOCAL_MODEL: str = "local-model"

    VECTOR_DB_BACKEND: str = "memory"
    VECTOR_DB_CONNECTION_URL: Optional[str] = None
    VECTOR_DB_COLLECTION_NAME: str = "default"
    VECTOR_DB_DIMENSION: int = 1536

    POSTGRES_URL: Optional[str] = None
    REDIS_URL: Optional[str] = None
    REDIS_TTL: int = 3600

    COMPUTE_BACKEND: str = "local"
    COMPUTE_DOCKER_IMAGE: Optional[str] = None
    COMPUTE_CPU_LIMIT: float = 1.0
    COMPUTE_MEMORY_LIMIT: str = "512m"
    COMPUTE_TIMEOUT: int = 60

    LOG_LEVEL: str = "INFO"
