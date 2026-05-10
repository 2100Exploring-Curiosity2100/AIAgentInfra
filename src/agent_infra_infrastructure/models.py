from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class LLMProviderConfig(BaseModel):
    """LLM 提供者配置"""
    provider_name: str = Field(..., description="提供者名称")
    model_name: str = Field(..., description="模型名称")
    api_key: Optional[str] = Field(default=None, description="API 密钥")
    base_url: Optional[str] = Field(default=None, description="API 基础 URL")
    temperature: float = Field(default=0.7, description="生成温度")
    max_tokens: int = Field(default=2048, description="最大生成 token 数")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class LLMRouterConfig(BaseModel):
    """LLM 路由配置"""
    default_provider: str = Field(..., description="默认提供者名称")
    providers: List[LLMProviderConfig] = Field(default_factory=list, description="提供者配置列表")
    fallback_provider: Optional[str] = Field(default=None, description="回退提供者名称")
    routing_strategy: Literal["round_robin", "priority", "least_latency"] = Field(
        default="round_robin", description="路由策略"
    )


class VectorDBConfig(BaseModel):
    """向量数据库配置"""
    backend: Literal["memory", "qdrant", "milvus", "elasticsearch"] = Field(
        default="memory", description="后端类型"
    )
    connection_url: Optional[str] = Field(default=None, description="连接 URL")
    collection_name: str = Field(default="default", description="集合名称")
    dimension: int = Field(default=1536, description="向量维度")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class StorageConfig(BaseModel):
    """存储配置"""
    postgres_url: Optional[str] = Field(default=None, description="PostgreSQL 连接 URL")
    redis_url: Optional[str] = Field(default=None, description="Redis 连接 URL")
    redis_ttl: int = Field(default=3600, description="Redis 缓存过期时间（秒）")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class ComputeConfig(BaseModel):
    """计算资源配置"""
    backend: Literal["docker", "local"] = Field(default="local", description="计算后端类型")
    docker_image: Optional[str] = Field(default=None, description="Docker 镜像名称")
    cpu_limit: float = Field(default=1.0, description="CPU 限制（核心数）")
    memory_limit: str = Field(default="512m", description="内存限制")
    timeout: int = Field(default=60, description="执行超时时间（秒）")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class InfrastructureConfig(BaseModel):
    """基础设施总配置"""
    llm: LLMRouterConfig = Field(..., description="LLM 路由配置")
    vector_db: VectorDBConfig = Field(default_factory=VectorDBConfig, description="向量数据库配置")
    storage: StorageConfig = Field(default_factory=StorageConfig, description="存储配置")
    compute: ComputeConfig = Field(default_factory=ComputeConfig, description="计算资源配置")
