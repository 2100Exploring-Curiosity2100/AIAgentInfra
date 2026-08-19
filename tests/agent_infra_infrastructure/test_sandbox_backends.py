"""沙箱计算后端测试：工厂分发、Cube 沙箱 HTTP 交互与 ComputeConfig 新字段"""

from typing import Any

import pytest

import agent_infra_infrastructure.compute.cube_sandbox as cube_module
import agent_infra_infrastructure.compute.k8s_backend as k8s_module
from agent_infra_infrastructure.compute import (
    CubeSandboxManager,
    DockerSandboxManager,
    create_compute_manager,
)
from agent_infra_infrastructure.models import ComputeConfig


class FakeResponse:
    def __init__(self, status_code: int = 200, data: dict[str, Any] | None = None):
        self.status_code = status_code
        self._data = data or {}

    def json(self) -> dict[str, Any]:
        return self._data


class FakeAsyncClient:
    responses: list[FakeResponse] = []
    calls: list[dict[str, Any]] = []
    init_kwargs: list[dict[str, Any]] = []

    def __init__(self, **kwargs: Any):
        FakeAsyncClient.init_kwargs.append(kwargs)

    async def __aenter__(self) -> "FakeAsyncClient":
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def request(
        self, method: str, path: str, json: dict[str, Any] | None = None
    ) -> FakeResponse:
        FakeAsyncClient.calls.append({"method": method, "path": path, "json": json})
        if FakeAsyncClient.responses:
            return FakeAsyncClient.responses.pop(0)
        return FakeResponse()


@pytest.fixture
def fake_httpx(monkeypatch):
    FakeAsyncClient.responses = []
    FakeAsyncClient.calls = []
    FakeAsyncClient.init_kwargs = []
    monkeypatch.setattr(cube_module.httpx, "AsyncClient", FakeAsyncClient)
    return FakeAsyncClient


def _cube_config() -> ComputeConfig:
    return ComputeConfig(
        backend="cube",
        sandbox_endpoint="http://cube.local",
        sandbox_api_key="secret-key",
    )


class TestComputeConfigNewFields:
    def test_defaults(self):
        config = ComputeConfig()
        assert config.backend == "local"
        assert config.sandbox_endpoint is None
        assert config.sandbox_api_key is None
        assert config.k8s_namespace == "default"

    def test_new_backends_accepted(self):
        assert ComputeConfig(backend="cube").backend == "cube"
        assert ComputeConfig(backend="k8s").backend == "k8s"


class TestCreateComputeManager:
    def test_docker_branch(self):
        manager = create_compute_manager(ComputeConfig(backend="docker"))
        assert isinstance(manager, DockerSandboxManager)

    def test_local_branch(self):
        manager = create_compute_manager(ComputeConfig(backend="local"))
        assert isinstance(manager, DockerSandboxManager)

    def test_cube_branch_requires_endpoint(self):
        with pytest.raises(ValueError):
            create_compute_manager(ComputeConfig(backend="cube"))

    def test_cube_branch(self):
        manager = create_compute_manager(_cube_config())
        assert isinstance(manager, CubeSandboxManager)

    def test_k8s_branch_missing_dependency(self, monkeypatch):
        monkeypatch.setattr(k8s_module, "client", None)
        with pytest.raises(RuntimeError, match="kubernetes"):
            create_compute_manager(ComputeConfig(backend="k8s"))


class TestCubeSandboxManager:
    def test_missing_endpoint_raises(self):
        with pytest.raises(ValueError, match="sandbox_endpoint"):
            CubeSandboxManager(ComputeConfig(backend="cube"))

    async def test_create_sandbox(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        fake_httpx.responses = [FakeResponse(data={"sandbox_id": "sb-1"})]
        sandbox_id = await manager.create_sandbox()
        assert sandbox_id == "sb-1"
        call = fake_httpx.calls[0]
        assert call["method"] == "POST"
        assert call["path"] == "/sandboxes"
        # 请求头包含 Bearer 认证，base_url 指向配置的 endpoint
        init = fake_httpx.init_kwargs[0]
        assert init["base_url"] == "http://cube.local"
        assert init["headers"]["Authorization"] == "Bearer secret-key"

    async def test_execute_code_auto_creates_sandbox(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        fake_httpx.responses = [
            FakeResponse(data={"sandbox_id": "sb-1"}),
            FakeResponse(data={"output": "hello"}),
        ]
        result = await manager.execute_code("print('hello')", timeout=30)
        assert result == "hello"
        assert fake_httpx.calls[0]["path"] == "/sandboxes"
        execute_call = fake_httpx.calls[1]
        assert execute_call["method"] == "POST"
        assert execute_call["path"] == "/sandboxes/sb-1/execute"
        assert execute_call["json"] == {
            "code": "print('hello')",
            "language": "python",
            "timeout": 30,
        }

    async def test_snapshot(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        fake_httpx.responses = [FakeResponse(data={"snapshot_id": "snap-1"})]
        snapshot_id = await manager.snapshot("sb-1")
        assert snapshot_id == "snap-1"
        assert fake_httpx.calls[0]["path"] == "/sandboxes/sb-1/snapshot"

    async def test_restore(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        fake_httpx.responses = [FakeResponse(data={"success": True})]
        assert await manager.restore("sb-1", "snap-1") is True
        call = fake_httpx.calls[0]
        assert call["path"] == "/sandboxes/sb-1/restore"
        assert call["json"] == {"snapshot_id": "snap-1"}

    async def test_clone(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        fake_httpx.responses = [FakeResponse(data={"sandbox_id": "sb-2"})]
        assert await manager.clone("sb-1") == "sb-2"
        assert fake_httpx.calls[0]["path"] == "/sandboxes/sb-1/clone"

    async def test_destroy(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        assert await manager.destroy("sb-1") is True
        call = fake_httpx.calls[0]
        assert call["method"] == "DELETE"
        assert call["path"] == "/sandboxes/sb-1"

    async def test_destroy_sandbox_interface(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        await manager.destroy_sandbox("sb-1")
        assert fake_httpx.calls[0]["method"] == "DELETE"

    async def test_http_error_raises_runtime_error(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        fake_httpx.responses = [FakeResponse(status_code=500)]
        with pytest.raises(RuntimeError, match="500"):
            await manager.create_sandbox()

    async def test_network_error_wrapped_as_runtime_error(self, monkeypatch):
        """网络异常（httpx.HTTPError）统一封装为 RuntimeError"""
        import httpx

        class ErrorAsyncClient(FakeAsyncClient):
            async def request(
                self, method: str, path: str, json: dict[str, Any] | None = None
            ) -> FakeResponse:
                raise httpx.ConnectError("连接失败")

        monkeypatch.setattr(cube_module.httpx, "AsyncClient", ErrorAsyncClient)
        manager = CubeSandboxManager(_cube_config())
        with pytest.raises(RuntimeError, match="Cube 沙箱网络异常"):
            await manager.create_sandbox()

    async def test_create_sandbox_without_id_raises(self, fake_httpx):
        manager = CubeSandboxManager(_cube_config())
        fake_httpx.responses = [FakeResponse(data={})]
        with pytest.raises(RuntimeError):
            await manager.create_sandbox()


class TestK8sJobManager:
    def test_missing_dependency_raises(self, monkeypatch):
        monkeypatch.setattr(k8s_module, "client", None)
        with pytest.raises(RuntimeError, match="pip install agent-infra"):
            k8s_module.K8sJobManager(ComputeConfig(backend="k8s"))
