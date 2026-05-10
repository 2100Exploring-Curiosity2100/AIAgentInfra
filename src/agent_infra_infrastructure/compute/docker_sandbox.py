import asyncio
import subprocess
import uuid
from typing import Any, Dict, Optional

import structlog

from ..models import ComputeConfig
from .base import BaseComputeManager

logger = structlog.stdlib.get_logger(__name__)

try:
    import docker
    _DOCKER_AVAILABLE = True
except ImportError:
    _DOCKER_AVAILABLE = False


class DockerSandboxManager(BaseComputeManager):
    """Docker 沙箱管理器"""

    def __init__(self, config: ComputeConfig) -> None:
        self.config = config
        self._client: Any = None
        self._containers: Dict[str, Any] = {}

        if not _DOCKER_AVAILABLE:
            logger.warning("docker 库未安装，Docker 沙箱将使用模拟模式")
            return

        try:
            self._client = docker.from_env()
            logger.info("已连接 Docker 守护进程")
        except Exception as e:
            logger.warning("无法连接 Docker 守护进程", error=str(e))
            self._client = None

    async def execute_code(
        self,
        code: str,
        language: str = "python",
        timeout: Optional[int] = None,
    ) -> str:
        """在 Docker 沙箱中执行代码"""
        effective_timeout = timeout or self.config.timeout

        if not _DOCKER_AVAILABLE or self._client is None:
            logger.warning("Docker 不可用，使用本地模拟执行")
            return await self._local_execute(code, language, effective_timeout)

        image = self.config.docker_image or self._get_default_image(language)
        try:
            container = self._client.containers.run(
                image=image,
                command=self._build_command(code, language),
                cpu_quota=int(self.config.cpu_limit * 100000),
                mem_limit=self.config.memory_limit,
                detach=True,
                remove=True,
            )
            try:
                result = container.wait(timeout=effective_timeout)
                output = container.logs().decode("utf-8")
                if result.get("StatusCode", 0) != 0:
                    return f"[执行错误]\n{output}"
                return output
            except Exception as e:
                container.stop()
                return f"[执行超时或错误] {str(e)}"
        except Exception as e:
            logger.error("Docker 执行失败", error=str(e))
            return f"[Docker 执行失败] {str(e)}"

    async def _local_execute(self, code: str, language: str, timeout: int) -> str:
        """本地模拟执行代码"""
        if language == "python":
            try:
                proc = await asyncio.create_subprocess_exec(
                    "python", "-c", code,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=timeout
                )
                if proc.returncode == 0:
                    return stdout.decode("utf-8")
                return f"[执行错误]\n{stderr.decode('utf-8')}"
            except asyncio.TimeoutError:
                return f"[执行超时] 超过 {timeout} 秒"
            except Exception as e:
                return f"[本地执行失败] {str(e)}"
        else:
            return f"[不支持的语言] {language}，仅支持 python"

    async def create_sandbox(self, config: Optional[Dict[str, Any]] = None) -> str:
        """创建 Docker 沙箱容器"""
        if not _DOCKER_AVAILABLE or self._client is None:
            sandbox_id = str(uuid.uuid4())[:8]
            logger.info("Docker 不可用，创建模拟沙箱", sandbox_id=sandbox_id)
            return sandbox_id

        image = (config or {}).get("docker_image", self.config.docker_image or "python:3.10-slim")
        try:
            container = self._client.containers.create(
                image=image,
                command="tail -f /dev/null",
                cpu_quota=int(self.config.cpu_limit * 100000),
                mem_limit=self.config.memory_limit,
                detach=True,
            )
            container.start()
            self._containers[container.id] = container
            logger.info("已创建 Docker 沙箱", container_id=container.id[:12])
            return container.id
        except Exception as e:
            logger.error("创建 Docker 沙箱失败", error=str(e))
            sandbox_id = str(uuid.uuid4())[:8]
            return sandbox_id

    async def destroy_sandbox(self, sandbox_id: str) -> None:
        """销毁 Docker 沙箱容器"""
        if not _DOCKER_AVAILABLE or self._client is None:
            logger.info("Docker 不可用，销毁模拟沙箱", sandbox_id=sandbox_id)
            return

        container = self._containers.pop(sandbox_id, None)
        if container:
            try:
                container.stop()
                container.remove()
                logger.info("已销毁 Docker 沙箱", container_id=sandbox_id[:12])
            except Exception as e:
                logger.warning("销毁 Docker 沙箱失败", error=str(e))

    def _get_default_image(self, language: str) -> str:
        """根据语言获取默认 Docker 镜像"""
        image_map = {
            "python": "python:3.10-slim",
            "javascript": "node:18-slim",
            "typescript": "node:18-slim",
        }
        return image_map.get(language, "python:3.10-slim")

    def _build_command(self, code: str, language: str) -> list:
        """根据语言构建执行命令"""
        if language == "python":
            return ["python", "-c", code]
        elif language in ("javascript", "typescript"):
            return ["node", "-e", code]
        return ["python", "-c", code]
