
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True
    )

    LOG_LEVEL: str = "INFO"
    SERVICE_NAME: str = "agent-infra-access"
    API_KEYS: list[str] = ["test-key-123", "test-key-456"]
    STATIC_DIR: str = "static"
    SLACK_BOT_TOKEN: str | None = None
    DISCORD_BOT_TOKEN: str | None = None

    # 会话存储：memory（默认，单副本）或 redis（多副本共享）
    SESSION_STORE: str = "memory"
    REDIS_URL: str | None = None
    # 会话/消息 TTL（秒）；为空表示不过期
    SESSION_TTL: int | None = None

    # ---- RBAC：API Key → 角色映射（JSON 字符串，如 {"key1": ["admin"]}）----
    # 未显式配置的角色默认拥有 admin 权限（向后兼容）。
    API_KEY_ROLES: dict[str, list[str]] = {}

    # ---- 限流 ----
    # 限流后端：memory（默认，单进程）或 redis（多副本共享，需 REDIS_URL）
    RATE_LIMIT_STORE: str = "memory"
    RATE_LIMIT_MAX_REQUESTS: int = 100
    RATE_LIMIT_WINDOW_SECONDS: int = 60

    # ---- 下游调用韧性 ----
    # 下游（LLM/工具）调用超时（秒）；超时即中断并向上抛异常
    DOWNSTREAM_TIMEOUT_SECONDS: float = 30.0
    # 熔断器：默认关闭；开启后下游连续失败达到阈值则自动熔断
    ENABLE_CIRCUIT_BREAKER: bool = False
    CIRCUIT_BREAKER_FAILURE_THRESHOLD: int = 5
    CIRCUIT_BREAKER_RECOVERY_SECONDS: int = 30

    # ---- 可观测与运维 ----
    METRICS_ENABLED: bool = True
    GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS: int = 30

    @property
    def using_default_api_keys(self) -> bool:
        """是否仍在使用内置的默认测试密钥（生产环境必须为 False）"""
        return set(self.API_KEYS) <= {"test-key-123", "test-key-456"}
