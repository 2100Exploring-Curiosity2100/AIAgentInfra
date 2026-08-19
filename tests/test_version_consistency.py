"""版本号一致性测试

覆盖：五个子包 __version__ 与 pyproject 声明的 v0.3.0 一致，
FastAPI 应用版本从 agent_infra_access.__version__ 读取（不再硬编码）。
"""

import agent_infra_access
import agent_infra_agent
import agent_infra_capability
import agent_infra_infrastructure
import agent_infra_orchestration

EXPECTED_VERSION = "0.3.0"


def test_all_subpackage_versions_are_aligned():
    versions = {
        "access": agent_infra_access.__version__,
        "agent": agent_infra_agent.__version__,
        "capability": agent_infra_capability.__version__,
        "infrastructure": agent_infra_infrastructure.__version__,
        "orchestration": agent_infra_orchestration.__version__,
    }
    assert set(versions.values()) == {EXPECTED_VERSION}, versions


def test_fastapi_app_version_follows_package_version():
    from agent_infra_access.api.main import app

    assert app.version == agent_infra_access.__version__
    assert app.version == EXPECTED_VERSION
