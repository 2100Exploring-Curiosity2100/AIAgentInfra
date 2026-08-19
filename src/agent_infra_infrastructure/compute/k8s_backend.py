"""Kubernetes Job 计算后端

以 K8s Job 运行任务，Pod 资源限制取自 ComputeConfig；
kubernetes 为可选依赖，未安装时构造抛 RuntimeError。
"""

import asyncio
import time
import uuid
from typing import Any

import structlog

from ..models import ComputeConfig
from .base import BaseComputeManager

try:
    from kubernetes import client
    from kubernetes import config as k8s_config
except ImportError:
    client = None  # type: ignore[assignment]
    k8s_config = None  # type: ignore[assignment]

logger = structlog.stdlib.get_logger(__name__)


class K8sJobManager(BaseComputeManager):
    """基于 Kubernetes Job 的计算资源管理器"""

    def __init__(self, config: ComputeConfig) -> None:
        if client is None:
            raise RuntimeError("需要安装 kubernetes: pip install agent-infra[k8s]")
        self.config = config
        self._kube_config_loaded = False

    def _ensure_kube_config(self) -> None:
        """加载 K8s 配置，优先集群内配置"""
        if self._kube_config_loaded:
            return
        try:
            k8s_config.load_incluster_config()
        except Exception:
            k8s_config.load_kube_config()
        self._kube_config_loaded = True

    async def execute_code(
        self,
        code: str,
        language: str = "python",
        timeout: int | None = None,
    ) -> str:
        """以 K8s Job 执行代码并返回 Pod 日志"""
        effective_timeout = timeout or self.config.timeout
        return await asyncio.to_thread(self._run_job, code, language, effective_timeout)

    def _run_job(self, code: str, language: str, timeout: int) -> str:
        """同步创建 Job、等待完成并收集日志（在线程中运行）"""
        self._ensure_kube_config()
        job_name = f"agent-job-{uuid.uuid4().hex[:8]}"
        namespace = self.config.k8s_namespace
        batch_api = client.BatchV1Api()
        job = self._build_job(job_name, code, language, timeout)
        batch_api.create_namespaced_job(namespace=namespace, body=job)
        logger.info("已创建 K8s Job", job_name=job_name, namespace=namespace)
        try:
            return self._wait_and_collect(job_name, namespace, timeout)
        finally:
            try:
                batch_api.delete_namespaced_job(
                    name=job_name,
                    namespace=namespace,
                    propagation_policy="Background",
                )
            except Exception as e:
                logger.warning("清理 K8s Job 失败", job_name=job_name, error=str(e))

    def _build_job(self, job_name: str, code: str, language: str, timeout: int) -> Any:
        """构造 K8s Job 清单，资源限制取自 ComputeConfig"""
        container = client.V1Container(
            name="runner",
            image=self.config.docker_image or self._get_default_image(language),
            command=self._build_command(code, language),
            resources=client.V1ResourceRequirements(
                limits={
                    "cpu": str(self.config.cpu_limit),
                    "memory": self.config.memory_limit,
                }
            ),
        )
        template = client.V1PodTemplateSpec(
            metadata=client.V1ObjectMeta(labels={"job-name": job_name}),
            spec=client.V1PodSpec(containers=[container], restart_policy="Never"),
        )
        return client.V1Job(
            metadata=client.V1ObjectMeta(name=job_name),
            spec=client.V1JobSpec(
                template=template,
                backoff_limit=0,
                active_deadline_seconds=timeout,
            ),
        )

    def _wait_and_collect(self, job_name: str, namespace: str, timeout: int) -> str:
        """轮询 Job 状态直至完成，返回 Pod 日志"""
        batch_api = client.BatchV1Api()
        core_api = client.CoreV1Api()
        deadline = time.monotonic() + timeout
        failed = False
        while time.monotonic() < deadline:
            status = batch_api.read_namespaced_job_status(job_name, namespace).status
            if status.succeeded:
                break
            if status.failed:
                failed = True
                break
            time.sleep(1)
        else:
            return f"[执行超时] K8s Job {job_name} 超过 {timeout} 秒"
        pods = core_api.list_namespaced_pod(
            namespace, label_selector=f"job-name={job_name}"
        )
        if not pods.items:
            return "[K8s Job 无 Pod 输出]"
        log = core_api.read_namespaced_pod_log(pods.items[0].metadata.name, namespace)
        if failed:
            return f"[执行错误]\n{log}"
        return str(log)

    async def create_sandbox(self, config: dict[str, Any] | None = None) -> str:
        """K8s 后端按 Job 运行任务，此处返回逻辑沙箱 ID"""
        sandbox_id = f"k8s-{uuid.uuid4().hex[:8]}"
        logger.info("已创建 K8s 逻辑沙箱", sandbox_id=sandbox_id)
        return sandbox_id

    async def destroy_sandbox(self, sandbox_id: str) -> None:
        """销毁逻辑沙箱（Job 在执行结束后已自动清理）"""
        logger.info("已销毁 K8s 逻辑沙箱", sandbox_id=sandbox_id)

    @staticmethod
    def _get_default_image(language: str) -> str:
        """根据语言获取默认镜像"""
        image_map = {
            "python": "python:3.10-slim",
            "javascript": "node:18-slim",
            "typescript": "node:18-slim",
        }
        return image_map.get(language, "python:3.10-slim")

    @staticmethod
    def _build_command(code: str, language: str) -> list[str]:
        """根据语言构建容器执行命令"""
        if language in ("javascript", "typescript"):
            return ["node", "-e", code]
        return ["python", "-c", code]
