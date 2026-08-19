from typing import Any, Literal

from pydantic import BaseModel, Field


class LLMProviderConfig(BaseModel):
    """LLM 提供者配置"""
    provider_name: str = Field(..., description="提供者名称")
    model_name: str = Field(..., description="模型名称")
    api_key: str | None = Field(default=None, description="API 密钥")
    base_url: str | None = Field(default=None, description="API 基础 URL")
    temperature: float = Field(default=0.7, description="生成温度")
    max_tokens: int = Field(default=2048, description="最大生成 token 数")
    # 推理力度（HermesAgent v0.19 特性：支持 max/ultra 档位）
    # 取值建议："low" / "medium" / "high" / "max" / "ultra"，或具体数字（如 0.0-1.0）
    reasoning_effort: str | None = Field(
        default=None,
        description="推理力度档位（max/ultra 等），由支持该参数的模型后端透传",
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class LLMRouterConfig(BaseModel):
    """LLM 路由配置"""
    default_provider: str = Field(..., description="默认提供者名称")
    providers: list[LLMProviderConfig] = Field(default_factory=list, description="提供者配置列表")
    fallback_provider: str | None = Field(default=None, description="回退提供者名称")
    routing_strategy: Literal["round_robin", "priority", "least_latency", "cost_aware"] = Field(
        default="round_robin", description="路由策略"
    )


class VectorDBConfig(BaseModel):
    """向量数据库配置"""
    backend: Literal["memory", "qdrant", "milvus", "elasticsearch"] = Field(
        default="memory", description="后端类型"
    )
    connection_url: str | None = Field(default=None, description="连接 URL")
    collection_name: str = Field(default="default", description="集合名称")
    dimension: int = Field(default=1536, description="向量维度")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class GraphDBConfig(BaseModel):
    """图数据库配置"""
    backend: Literal["memory", "neo4j", "nebula"] = Field(
        default="memory", description="后端类型"
    )
    connection_url: str | None = Field(default=None, description="连接 URL")
    username: str | None = Field(default=None, description="用户名")
    password: str | None = Field(default=None, description="密码")
    database: str = Field(default="default", description="Neo4j 数据库名或 Nebula space 名")
    pool_size: int = Field(default=10, description="连接池大小")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class StorageConfig(BaseModel):
    """存储配置"""
    postgres_url: str | None = Field(default=None, description="PostgreSQL 连接 URL")
    redis_url: str | None = Field(default=None, description="Redis 连接 URL")
    redis_ttl: int = Field(default=3600, description="Redis 缓存过期时间（秒）")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class ComputeConfig(BaseModel):
    """计算资源配置"""
    backend: Literal["docker", "local", "cube", "k8s"] = Field(
        default="local", description="计算后端类型"
    )
    docker_image: str | None = Field(default=None, description="Docker 镜像名称")
    cpu_limit: float = Field(default=1.0, description="CPU 限制（核心数）")
    memory_limit: str = Field(default="512m", description="内存限制")
    timeout: int = Field(default=60, description="执行超时时间（秒）")
    sandbox_endpoint: str | None = Field(default=None, description="Cube 沙箱服务地址")
    sandbox_api_key: str | None = Field(default=None, description="Cube 沙箱 API 密钥")
    k8s_namespace: str = Field(default="default", description="K8s 命名空间")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class LLMOpsConfig(BaseModel):
    """LLMOps 配置"""
    enable_cost_tracking: bool = Field(default=False, description="是否启用成本追踪")
    budget_limit: float | None = Field(default=None, description="预算上限")
    default_tier: Literal["premium", "standard", "economy"] = Field(
        default="standard", description="默认模型档位"
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")


class InfrastructureConfig(BaseModel):
    """基础设施总配置"""
    llm: LLMRouterConfig = Field(..., description="LLM 路由配置")
    vector_db: VectorDBConfig = Field(default_factory=VectorDBConfig, description="向量数据库配置")
    graph_db: GraphDBConfig = Field(default_factory=GraphDBConfig, description="图数据库配置")
    storage: StorageConfig = Field(default_factory=StorageConfig, description="存储配置")
    compute: ComputeConfig = Field(default_factory=ComputeConfig, description="计算资源配置")
    llm_ops: LLMOpsConfig = Field(default_factory=LLMOpsConfig, description="LLMOps 配置")
