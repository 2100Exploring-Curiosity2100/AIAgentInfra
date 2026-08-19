"""计算后端工厂

根据 ComputeConfig.backend 分发到对应的计算管理器实现。
"""

import structlog

from ..models import ComputeConfig
from .base import BaseComputeManager
from .cube_sandbox import CubeSandboxManager
from .docker_sandbox import DockerSandboxManager
from .k8s_backend import K8sJobManager

logger = structlog.stdlib.get_logger(__name__)


def create_compute_manager(config: ComputeConfig) -> BaseComputeManager:
    """根据配置创建计算管理器（docker/local/cube/k8s）"""
    backend = config.backend
    if backend in ("docker", "local"):
        return DockerSandboxManager(config)
    if backend == "cube":
        return CubeSandboxManager(config)
    if backend == "k8s":
        return K8sJobManager(config)
    raise ValueError(f"未知的计算后端类型: {backend}")
