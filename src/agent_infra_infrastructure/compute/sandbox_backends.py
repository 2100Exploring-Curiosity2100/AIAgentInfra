"""可插拔沙箱后端架构

灵感来源：DeepAgents v0.7.0 Pluggable Sandbox Support
核心能力：支持 Modal、Daytona、Runloop 等远程沙箱，以及本地 Docker 沙箱

上游演进参考（v0.4 → v0.7.0）：
- v0.4.0：新增 langchain-modal / langchain-daytona / langchain-runloop 集成包
- v0.5.0：后端协议兼容二进制文件，实例化方式简化
- v0.6.0：CodeInterpreterMiddleware（实验性，QuickJS 运行时代码执行）
- v0.7.0：移除后端兼容层（须传入具体 BackendProtocol 实例），文件系统工具支持
  delete / 覆盖写 / 工具白名单 / read_file 分页 / grep-glob 防卡死截断
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import asyncio
import structlog

from agent_infra_infrastructure.utils.retry import async_retry
from agent_infra_orchestration.observability.metrics import (
    increment_sandbox_execute_counter,
    increment_sandbox_execute_error_counter,
    increment_sandbox_execute_timeout_counter,
)

logger = structlog.get_logger(__name__)


@dataclass
class SandboxFileResult:
    """沙箱文件操作结果"""
    path: str
    content: bytes | None = None
    error: str | None = None


@dataclass
class SandboxExecuteResult:
    """沙箱执行结果"""
    output: str
    exit_code: int
    truncated: bool = False
    error: str | None = None


class BaseSandboxBackend(ABC):
    """沙箱后端抽象基类

    所有沙箱后端（Docker、Modal、Daytona、Runloop 等）必须实现此接口

    v0.7.0 新增：工具白名单（tool_allowlist）、文件删除（delete_file）、
    分页读取（read_file 的 offset/limit），对齐 DeepAgents v0.7.0 文件系统工具增强。
    """

    # 工具白名单：非空时仅允许列表内的工具/命令前缀；None 表示不限制
    tool_allowlist: list[str] | None = None

    def _is_tool_allowed(self, tool_name: str) -> bool:
        """检查工具/命令是否在白名单内（HermesAgent/DeepAgents v0.7 工具白名单特性）"""
        if not self.tool_allowlist:
            return True
        return any(tool_name == t or tool_name.startswith(t) for t in self.tool_allowlist)

    @abstractmethod
    async def execute(
        self,
        command: str,
        cwd: str | None = None,
        timeout: float | None = None,
    ) -> SandboxExecuteResult:
        """在沙箱中执行命令

        timeout: 执行超时（秒）。超时应终止进程并返回非 0 退出码，
        避免失控命令永久阻塞事件循环。None 表示使用后端默认超时（120s）。
        """
        ...

    async def delete_file(self, path: str) -> SandboxFileResult:
        """删除文件（DeepAgents v0.7.0 新增）

        默认实现交由子类覆盖；基类提供受白名单约束的安全校验骨架。
        """
        if not self._is_tool_allowed("delete_file"):
            return SandboxFileResult(path=path, error="工具不在白名单内: delete_file")
        raise NotImplementedError("子类需实现 delete_file")

    async def read_file(
        self, path: str, offset: int = 0, limit: int | None = None
    ) -> SandboxFileResult:
        """分页读取文件（DeepAgents v0.7.0 read_file 分页特性）

        默认实现交由子类覆盖；基类提供受白名单约束的安全校验骨架。
        """
        if not self._is_tool_allowed("read_file"):
            return SandboxFileResult(path=path, error="工具不在白名单内: read_file")
        raise NotImplementedError("子类需实现 read_file")

    @abstractmethod
    async def upload_files(self, files: list[tuple[str, bytes]]) -> None:
        """上传文件到沙箱"""
        ...

    @abstractmethod
    async def download_files(self, paths: list[str]) -> list[SandboxFileResult]:
        """从沙箱下载文件"""
        ...

    @abstractmethod
    async def start(self) -> None:
        """启动沙箱"""
        ...

    @abstractmethod
    async def stop(self) -> None:
        """停止沙箱"""
        ...

    @property
    @abstractmethod
    def sandbox_id(self) -> str | None:
        """沙箱唯一标识"""
        ...

    @property
    @abstractmethod
    def backend_name(self) -> str:
        """后端名称"""
        ...


class LocalShellBackend(BaseSandboxBackend):
    """本地 Shell 后端（默认，无隔离）"""

    def __init__(
        self,
        working_dir: str | None = None,
        tool_allowlist: list[str] | None = None,
    ):
        self._working_dir = working_dir
        self._sandbox_id: str | None = None
        self.tool_allowlist = tool_allowlist
        self._logger = logger.bind(component="LocalShellBackend")

    @property
    def sandbox_id(self) -> str | None:
        return self._sandbox_id

    @property
    def backend_name(self) -> str:
        return "local_shell"

    async def start(self) -> None:
        import uuid
        self._sandbox_id = f"local_{uuid.uuid4().hex[:8]}"
        self._logger.info("本地 Shell 后端已启动", sandbox_id=self._sandbox_id)

    async def stop(self) -> None:
        self._logger.info("本地 Shell 后端已停止", sandbox_id=self._sandbox_id)
        self._sandbox_id = None

    async def execute(
        self, command: str, cwd: str | None = None, timeout: float | None = None
    ) -> SandboxExecuteResult:
        import asyncio

        # 默认超时 120s，避免失控命令永久阻塞事件循环
        effective_timeout = timeout if timeout is not None else 120.0
        work_dir = cwd or self._working_dir

        async def _run_once() -> SandboxExecuteResult:
            try:
                proc = await asyncio.create_subprocess_shell(
                    command,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    cwd=work_dir,
                )
                try:
                    stdout, _ = await asyncio.wait_for(proc.communicate(), effective_timeout)
                except asyncio.TimeoutError:
                    # 超时：强制终止子进程，返回非 0 退出码与截断输出
                    self._logger.warning(
                        "本地命令执行超时，终止进程",
                        command=command,
                        timeout=effective_timeout,
                    )
                    try:
                        proc.kill()
                        await proc.wait()
                    except ProcessLookupError:
                        pass
                    partial = b""
                    if proc.stdout is not None:
                        try:
                            partial = await proc.stdout.read()
                        except Exception:
                            partial = b""
                    return SandboxExecuteResult(
                        output=partial.decode("utf-8", errors="replace"),
                        exit_code=124,  # 124 为超时惯例退出码
                        truncated=True,
                        error=f"命令执行超时（>{effective_timeout}s）",
                    )
                return SandboxExecuteResult(
                    output=stdout.decode("utf-8", errors="replace"),
                    exit_code=proc.returncode or 0,
                )
            except OSError as e:
                # 启动失败（资源暂不可用等）交由外层重试；非 OSError 直接降级返回
                self._logger.warning("本地命令启动失败", command=command, error=str(e))
                raise

        # O6：对子进程启动等瞬时故障增加指数退避重试，最终降级为错误结果
        try:
            result = await async_retry(
                max_attempts=3,
                base_delay=0.2,
                max_delay=2.0,
                retry_on=(OSError,),
            )(_run_once)()
        except OSError as e:
            result = SandboxExecuteResult(
                output="",
                exit_code=1,
                error=str(e),
            )

        # O5 可观测性：沙箱执行计数（成功/错误/超时分别上报）
        increment_sandbox_execute_counter()
        if result.exit_code == 124:
            increment_sandbox_execute_timeout_counter()
        elif result.exit_code != 0 or result.error:
            increment_sandbox_execute_error_counter()
        return result

    def _resolve_safe_path(self, path: str) -> "tuple[str | None, SandboxFileResult | None]":
        """将文件操作路径解析为安全的绝对路径，防止路径穿越（../ 逃逸工作目录，O4）。

        返回 (abs_path, error_result)：
        - 解析成功时 abs_path 为绝对路径且始终位于 working_dir 内（若设置了 working_dir），error_result 为 None；
        - 校验失败时 abs_path 为 None，error_result 为包含错误信息的 SandboxFileResult。
        未设置 working_dir（无隔离模式）时，仅允许绝对路径，相对路径视为不安全予以拒绝。
        """
        import os

        if os.path.isabs(path):
            abs_path = os.path.abspath(path)
        elif self._working_dir:
            abs_path = os.path.abspath(os.path.join(self._working_dir, path))
        else:
            # 无隔离模式禁止相对路径，避免逃逸到不可预期目录
            return None, SandboxFileResult(
                path=path, error="未配置工作目录时不允许使用相对路径"
            )

        if self._working_dir:
            base = os.path.abspath(self._working_dir)
            # 校验解析后的路径确实位于工作目录内（防止 ../ 穿越）
            if abs_path != base and not abs_path.startswith(base + os.sep):
                return None, SandboxFileResult(
                    path=path, error=f"路径越界，超出允许的工作目录: {base}"
                )
        return abs_path, None

    async def upload_files(self, files: list[tuple[str, bytes]]) -> None:
        import os
        for path, content in files:
            abs_path, err = self._resolve_safe_path(path)
            if err is not None:
                self._logger.warning("上传文件被拒绝", path=path, error=err.error)
                continue
            os.makedirs(os.path.dirname(abs_path), exist_ok=True)
            with open(abs_path, "wb") as f:
                f.write(content)

    async def download_files(self, paths: list[str]) -> list[SandboxFileResult]:
        import os
        results = []
        for path in paths:
            abs_path, err = self._resolve_safe_path(path)
            if err is not None:
                results.append(err)
                continue
            try:
                with open(abs_path, "rb") as f:
                    results.append(SandboxFileResult(path=path, content=f.read()))
            except Exception as e:
                results.append(SandboxFileResult(path=path, error=str(e)))
        return results

    async def delete_file(self, path: str) -> SandboxFileResult:
        """删除本地文件（DeepAgents v0.7.0 新增）"""
        import os

        if not self._is_tool_allowed("delete_file"):
            return SandboxFileResult(path=path, error="工具不在白名单内: delete_file")

        abs_path, err = self._resolve_safe_path(path)
        if err is not None:
            self._logger.warning("删除文件被拒绝", path=path, error=err.error)
            return err
        try:
            if not os.path.exists(abs_path):
                return SandboxFileResult(path=path, error="文件不存在")
            os.remove(abs_path)
            self._logger.info("已删除文件", path=abs_path)
            return SandboxFileResult(path=path, content=b"")
        except Exception as e:
            self._logger.error("删除文件失败", path=abs_path, error=str(e))
            return SandboxFileResult(path=path, error=str(e))

    async def read_file(
        self, path: str, offset: int = 0, limit: int | None = None
    ) -> SandboxFileResult:
        """分页读取本地文件（DeepAgents v0.7.0 read_file 分页特性）

        offset: 起始行（0 基）；limit: 读取行数，None 表示读到结尾。
        """
        import os

        if not self._is_tool_allowed("read_file"):
            return SandboxFileResult(path=path, error="工具不在白名单内: read_file")

        abs_path, err = self._resolve_safe_path(path)
        if err is not None:
            self._logger.warning("读取文件被拒绝", path=path, error=err.error)
            return err
        try:
            if not os.path.exists(abs_path):
                return SandboxFileResult(path=path, error="文件不存在")
            with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            sliced = lines[offset:(offset + limit) if limit is not None else None]
            content = "".join(sliced).encode("utf-8")
            return SandboxFileResult(path=path, content=content)
        except Exception as e:
            self._logger.error("读取文件失败", path=abs_path, error=str(e))
            return SandboxFileResult(path=path, error=str(e))


class ModalSandboxBackend(BaseSandboxBackend):
    """Modal 远程沙箱后端

    需要 pip install langchain-modal
    """

    def __init__(self, app_name: str = "agent-infra", setup_script: str | None = None):
        self._app_name = app_name
        self._setup_script = setup_script
        self._sandbox: Any = None
        self._sandbox_id: str | None = None
        self._logger = logger.bind(component="ModalSandboxBackend")

    @property
    def sandbox_id(self) -> str | None:
        return self._sandbox_id

    @property
    def backend_name(self) -> str:
        return "modal"

    async def start(self) -> None:
        try:
            import modal
            app = modal.App.lookup(self._app_name, create_if_missing=True)
            self._sandbox = modal.Sandbox.create(app=app, timeout=300)
            self._sandbox_id = self._sandbox.object_id
            self._logger.info("Modal 沙箱已启动", sandbox_id=self._sandbox_id)
        except ImportError:
            self._logger.error("modal 库未安装，请运行 pip install modal")
            raise
        except Exception as e:
            self._logger.error("Modal 沙箱启动失败", error=str(e))
            raise

    async def stop(self) -> None:
        if self._sandbox:
            try:
                self._sandbox.terminate()
            except Exception as e:
                self._logger.warning("Modal 沙箱停止失败", error=str(e))
            self._sandbox = None
            self._sandbox_id = None

    async def execute(
        self, command: str, cwd: str | None = None, timeout: float | None = None
    ) -> SandboxExecuteResult:
        if not self._sandbox:
            return SandboxExecuteResult(output="", exit_code=1, error="沙箱未启动")
        effective_timeout = timeout if timeout is not None else 120.0
        try:
            full_command = f"cd {cwd} && {command}" if cwd else command

            def _exec() -> SandboxExecuteResult:
                result = self._sandbox.exec(full_command)
                output = result.stdout.read() if result.stdout else ""
                return SandboxExecuteResult(
                    output=output,
                    exit_code=result.exit_code or 0,
                )

            return await asyncio.wait_for(
                asyncio.to_thread(_exec), effective_timeout
            )
        except asyncio.TimeoutError:
            self._logger.warning("Modal 命令执行超时", command=command, timeout=effective_timeout)
            return SandboxExecuteResult(
                output="", exit_code=124, truncated=True, error=f"命令执行超时（>{effective_timeout}s）"
            )
        except Exception as e:
            # O12 远程沙箱异常可观测：记录错误上下文便于排查
            self._logger.error("Modal 命令执行失败", command=command, error=str(e))
            return SandboxExecuteResult(output="", exit_code=1, error=str(e))

    async def upload_files(self, files: list[tuple[str, bytes]]) -> None:
        if not self._sandbox:
            return
        for path, content in files:
            self._sandbox.upload_file(path, content)

    async def download_files(self, paths: list[str]) -> list[SandboxFileResult]:
        if not self._sandbox:
            return [SandboxFileResult(path=p, error="沙箱未启动") for p in paths]
        results = []
        for path in paths:
            try:
                content = self._sandbox.download_file(path)
                results.append(SandboxFileResult(path=path, content=content))
            except Exception as e:
                results.append(SandboxFileResult(path=path, error=str(e)))
        return results


class DaytonaSandboxBackend(BaseSandboxBackend):
    """Daytona 远程沙箱后端

    需要 pip install langchain-daytona
    """

    def __init__(self, api_key: str | None = None):
        self._api_key = api_key
        self._sandbox: Any = None
        self._sandbox_id: str | None = None
        self._logger = logger.bind(component="DaytonaSandboxBackend")

    @property
    def sandbox_id(self) -> str | None:
        return self._sandbox_id

    @property
    def backend_name(self) -> str:
        return "daytona"

    async def start(self) -> None:
        try:
            from daytona import Daytona
            client = Daytona(api_key=self._api_key)
            self._sandbox = client.create()
            self._sandbox_id = self._sandbox.id
            self._logger.info("Daytona 沙箱已启动", sandbox_id=self._sandbox_id)
        except ImportError:
            self._logger.error("daytona 库未安装，请运行 pip install langchain-daytona")
            raise
        except Exception as e:
            self._logger.error("Daytona 沙箱启动失败", error=str(e))
            raise

    async def stop(self) -> None:
        if self._sandbox:
            try:
                self._sandbox.stop()
            except Exception as e:
                self._logger.warning("Daytona 沙箱停止失败", error=str(e))
            self._sandbox = None
            self._sandbox_id = None

    async def execute(
        self, command: str, cwd: str | None = None, timeout: float | None = None
    ) -> SandboxExecuteResult:
        if not self._sandbox:
            return SandboxExecuteResult(output="", exit_code=1, error="沙箱未启动")
        effective_timeout = timeout if timeout is not None else 120.0
        try:
            def _exec() -> SandboxExecuteResult:
                result = self._sandbox.process.execute_command(command, cwd=cwd)
                return SandboxExecuteResult(
                    output=result.output or "",
                    exit_code=result.exit_code or 0,
                )

            return await asyncio.wait_for(
                asyncio.to_thread(_exec), effective_timeout
            )
        except asyncio.TimeoutError:
            self._logger.warning("Daytona 命令执行超时", command=command, timeout=effective_timeout)
            return SandboxExecuteResult(
                output="", exit_code=124, truncated=True, error=f"命令执行超时（>{effective_timeout}s）"
            )
        except Exception as e:
            # O12 远程沙箱异常可观测
            self._logger.error("Daytona 命令执行失败", command=command, error=str(e))
            return SandboxExecuteResult(output="", exit_code=1, error=str(e))

    async def upload_files(self, files: list[tuple[str, bytes]]) -> None:
        if not self._sandbox:
            return
        for path, content in files:
            self._sandbox.fs.upload_file(path, content)

    async def download_files(self, paths: list[str]) -> list[SandboxFileResult]:
        if not self._sandbox:
            return [SandboxFileResult(path=p, error="沙箱未启动") for p in paths]
        results = []
        for path in paths:
            try:
                content = self._sandbox.fs.download_file(path)
                results.append(SandboxFileResult(path=path, content=content))
            except Exception as e:
                results.append(SandboxFileResult(path=path, error=str(e)))
        return results


class RunloopSandboxBackend(BaseSandboxBackend):
    """Runloop 远程沙箱后端

    需要 pip install langchain-runloop
    """

    def __init__(self, api_key: str | None = None, setup_script: str | None = None):
        self._api_key = api_key
        self._setup_script = setup_script
        self._devbox: Any = None
        self._sandbox_id: str | None = None
        self._logger = logger.bind(component="RunloopSandboxBackend")

    @property
    def sandbox_id(self) -> str | None:
        return self._sandbox_id

    @property
    def backend_name(self) -> str:
        return "runloop"

    async def start(self) -> None:
        try:
            from runloop_api_client import RunloopSDK
            client = RunloopSDK(bearer_token=self._api_key)
            self._devbox = client.devbox.create()
            self._sandbox_id = self._devbox.id
            self._logger.info("Runloop 沙箱已启动", sandbox_id=self._sandbox_id)
        except ImportError:
            self._logger.error("runloop 库未安装，请运行 pip install langchain-runloop")
            raise
        except Exception as e:
            self._logger.error("Runloop 沙箱启动失败", error=str(e))
            raise

    async def stop(self) -> None:
        if self._devbox:
            try:
                self._devbox.stop()
            except Exception as e:
                self._logger.warning("Runloop 沙箱停止失败", error=str(e))
            self._devbox = None
            self._sandbox_id = None

    async def execute(
        self, command: str, cwd: str | None = None, timeout: float | None = None
    ) -> SandboxExecuteResult:
        if not self._devbox:
            return SandboxExecuteResult(output="", exit_code=1, error="沙箱未启动")
        effective_timeout = timeout if timeout is not None else 120.0
        try:
            def _exec() -> SandboxExecuteResult:
                result = self._devbox.execute(command, cwd=cwd)
                return SandboxExecuteResult(
                    output=result.stdout or "",
                    exit_code=result.exit_code or 0,
                )

            return await asyncio.wait_for(
                asyncio.to_thread(_exec), effective_timeout
            )
        except asyncio.TimeoutError:
            self._logger.warning("Runloop 命令执行超时", command=command, timeout=effective_timeout)
            return SandboxExecuteResult(
                output="", exit_code=124, truncated=True, error=f"命令执行超时（>{effective_timeout}s）"
            )
        except Exception as e:
            # O12 远程沙箱异常可观测
            self._logger.error("Runloop 命令执行失败", command=command, error=str(e))
            return SandboxExecuteResult(output="", exit_code=1, error=str(e))

    async def upload_files(self, files: list[tuple[str, bytes]]) -> None:
        if not self._devbox:
            return
        for path, content in files:
            self._devbox.upload_file(path, content)

    async def download_files(self, paths: list[str]) -> list[SandboxFileResult]:
        if not self._devbox:
            return [SandboxFileResult(path=p, error="沙箱未启动") for p in paths]
        results = []
        for path in paths:
            try:
                content = self._devbox.download_file(path)
                results.append(SandboxFileResult(path=path, content=content))
            except Exception as e:
                results.append(SandboxFileResult(path=path, error=str(e)))
        return results


class SandboxBackendFactory:
    """沙箱后端工厂"""

    _BACKENDS = {
        "local": LocalShellBackend,
        "docker": None,  # 使用已有的 DockerSandboxManager
        "modal": ModalSandboxBackend,
        "daytona": DaytonaSandboxBackend,
        "runloop": RunloopSandboxBackend,
    }

    @classmethod
    def create(cls, backend_type: str, **kwargs) -> BaseSandboxBackend:
        """创建沙箱后端实例"""
        if backend_type == "docker":
            from agent_infra_infrastructure.models import ComputeConfig
            config = kwargs.get("config", ComputeConfig())
            return DockerSandboxAdapter(config)

        backend_cls = cls._BACKENDS.get(backend_type)
        if backend_cls is None:
            raise ValueError(
                f"未知的沙箱后端类型: {backend_type}，"
                f"支持: {list(cls._BACKENDS.keys())}"
            )
        return backend_cls(**kwargs)

    @classmethod
    def available_backends(cls) -> list[str]:
        """返回可用的后端列表"""
        return list(cls._BACKENDS.keys())


class DockerSandboxAdapter(BaseSandboxBackend):
    """Docker 沙箱适配器，将现有 DockerSandboxManager 适配为 BaseSandboxBackend"""

    def __init__(self, config: Any = None):
        from agent_infra_infrastructure.compute.docker_sandbox import DockerSandboxManager
        self._manager = DockerSandboxManager(config)
        self._sandbox_id: str | None = None
        self._logger = logger.bind(component="DockerSandboxAdapter")

    @property
    def sandbox_id(self) -> str | None:
        return self._sandbox_id

    @property
    def backend_name(self) -> str:
        return "docker"

    async def start(self) -> None:
        self._sandbox_id = await self._manager.create_sandbox()
        self._logger.info("Docker 沙箱已启动", sandbox_id=self._sandbox_id)

    async def stop(self) -> None:
        if self._sandbox_id:
            await self._manager.destroy_sandbox(self._sandbox_id)
            self._sandbox_id = None

    async def execute(
        self, command: str, cwd: str | None = None, timeout: float | None = None
    ) -> SandboxExecuteResult:
        effective_timeout = timeout if timeout is not None else 120.0
        try:
            result = await asyncio.wait_for(
                self._manager.execute_code(command, language="bash"),
                effective_timeout,
            )
            return SandboxExecuteResult(output=result, exit_code=0)
        except asyncio.TimeoutError:
            self._logger.warning("Docker 命令执行超时", command=command, timeout=effective_timeout)
            return SandboxExecuteResult(
                output="", exit_code=124, truncated=True, error=f"命令执行超时（>{effective_timeout}s）"
            )
        except Exception as e:
            # O12 远程沙箱异常可观测
            self._logger.error("Docker 命令执行失败", command=command, error=str(e))
            return SandboxExecuteResult(output="", exit_code=1, error=str(e))

    async def upload_files(self, files: list[tuple[str, bytes]]) -> None:
        self._logger.warning("Docker 沙箱暂不支持文件上传")

    async def download_files(self, paths: list[str]) -> list[SandboxFileResult]:
        self._logger.warning("Docker 沙箱暂不支持文件下载")
        return [SandboxFileResult(path=p, error="Docker 沙箱暂不支持文件下载") for p in paths]
