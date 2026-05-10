from agent_infra_access.config import Settings


def test_settings_defaults():
    settings = Settings()
    assert settings.LOG_LEVEL == "INFO"
    assert settings.SERVICE_NAME == "agent-infra-access"


def test_settings_env_vars(monkeypatch):
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("SERVICE_NAME", "test-service")
    settings = Settings()
    assert settings.LOG_LEVEL == "DEBUG"
    assert settings.SERVICE_NAME == "test-service"
