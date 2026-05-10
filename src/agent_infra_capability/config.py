from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class CapabilitySettings(BaseSettings):
    """能力层配置，从环境变量加载，使用CAP_前缀"""
    model_config = SettingsConfigDict(
        env_prefix="CAP_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )

    TOOLS_ENABLED: bool = True
    MEMORY_ENABLED: bool = True
    SKILLS_ENABLED: bool = True
    RAG_ENABLED: bool = True
    OBSERVABILITY_ENABLED: bool = True

    MEMORY_SHORT_TERM_MAX_ITEMS: int = 1000
    MEMORY_EPISODIC_TTL: int = 3600
    MEMORY_SEMANTIC_TOP_K: int = 5

    RAG_CHUNK_SIZE: int = 512
    RAG_CHUNK_OVERLAP: int = 64
    RAG_TOP_K: int = 5

    REDIS_URL: Optional[str] = None
    VECTOR_STORE_URL: Optional[str] = None

    PROMETHEUS_PORT: int = 9090
    ELASTICSEARCH_URL: Optional[str] = None

    CLAWHUB_API_URL: str = "https://api.openclaw.dev/clawhub/v1"
    CLAWHUB_API_KEY: Optional[str] = None

    LANGSMITH_API_KEY: Optional[str] = None
    LANGSMITH_PROJECT: str = "agent-infra-capability"
    LANGFUSE_PUBLIC_KEY: Optional[str] = None
    LANGFUSE_SECRET_KEY: Optional[str] = None
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"
