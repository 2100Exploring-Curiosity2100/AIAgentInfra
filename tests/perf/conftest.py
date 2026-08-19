"""perf 基准测试本地配置：注册 perf marker（不修改 pyproject.toml）"""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """注册 perf marker，避免未知 marker 告警"""
    config.addinivalue_line("markers", "perf: 轻量性能基准测试（阈值宽松，仅做数量级校验）")
