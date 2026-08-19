from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    """Agent 层配置，从 .env 文件加载，使用 AGENT_ 前缀

    v0.2.0 新增配置项：
    - KANBAN_ENABLED: Kanban 多代理协作系统（HermesAgent v0.20.3）
    - KANBAN_HEARTBEAT_INTERVAL: 心跳检测间隔
    - KANBAN_ZOMBIE_TIMEOUT: 僵尸任务超时
    - GOAL_ENABLED: 目标锁定机制（HermesAgent /goal）
    - GOAL_MAX_ACTIVE: 最大同时活跃目标数
    - GOAL_MAX_TURNS: 目标最大轮次
    - SANDBOX_BACKEND: 沙箱后端类型（DeepAgents v0.7.0）
    - ACTIVE_MEMORY_ENABLED: 主动记忆机制（OpenClaw Active Memory）
    - ACTIVE_MEMORY_RECALL_MODE: 记忆召回模式
    - ALLOWLIST_ENABLED: 渠道白名单安全机制
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="AGENT_",
        case_sensitive=True,
    )

    DEFAULT_TYPE: str = "general"
    MAX_RETRIES: int = 3
    TIMEOUT: int = 300
    EVOLUTION_ENABLED: bool = True
    PBC_ENABLED: bool = True
    EVOLUTION_MAX_EXPERIENCES: int = 1000
    EVOLUTION_LEARNING_INTERVAL: int = 10
    PBC_MAX_FIX_ITERATIONS: int = 3
    LOG_LEVEL: str = "INFO"
    SERVICE_NAME: str = "agent-infra-agent"

    # Kanban 多代理协作（HermesAgent v0.20.3）
    KANBAN_ENABLED: bool = True
    KANBAN_HEARTBEAT_INTERVAL: float = 30.0
    KANBAN_ZOMBIE_TIMEOUT: float = 90.0
    KANBAN_MAX_RETRIES: int = 3

    # 目标锁定（HermesAgent /goal）
    GOAL_ENABLED: bool = True
    GOAL_MAX_ACTIVE: int = 5
    GOAL_MAX_TURNS: int = 50

    # 可插拔沙箱后端（DeepAgents v0.7.0）
    SANDBOX_BACKEND: str = "docker"

    # 主动记忆（OpenClaw Active Memory）
    ACTIVE_MEMORY_ENABLED: bool = True
    ACTIVE_MEMORY_RECALL_MODE: str = "recent"
    ACTIVE_MEMORY_MAX_RECALL: int = 5

    # 子代理委派递归深度上限（防止 HERMES 链式委派自身导致无限递归）
    MAX_DISPATCH_DEPTH: int = 3

    # 渠道白名单（OpenClaw allowed_channels）
    ALLOWLIST_ENABLED: bool = True

    @classmethod
    def reload(cls) -> "AgentSettings":
        """重新从 .env 加载配置（O7 热更新）

        返回一个新的 AgentSettings 实例，其字段已反映磁盘上 .env 的最新值。
        调用方应将其持有引用替换为返回值，并调用各组件 apply 方法使运行参数生效。
        """
        fresh = cls()
        return fresh
