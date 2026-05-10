from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True
    )

    LOG_LEVEL: str = "INFO"
    SERVICE_NAME: str = "agent-infra-access"
    API_KEYS: List[str] = ["test-key-123", "test-key-456"]
    STATIC_DIR: str = "static"
    SLACK_BOT_TOKEN: Optional[str] = None
    DISCORD_BOT_TOKEN: Optional[str] = None
