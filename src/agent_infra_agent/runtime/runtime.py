"""Agent 运行时生命周期容器

提供 AgentRuntime：Agent 注册/启动/停止/重启、心跳检测（Hermes Kanban 心跳理念：
Agent 定期上报心跳，超时判定为僵尸）、僵尸回收、崩溃自动重启（最大重试次数可配）、
优雅关停（停止时依次调用 on_stop 钩子）。
"""

import asyncio
import time
from enum import Enum

import structlog
from pydantic import BaseModel, Field

from agent_infra_agent.base import BaseAgent
from agent_infra_agent.runtime.context import RuntimeContext
from agent_infra_agent.runtime.state import AgentStateSnapshot, AgentStateStore

logger = structlog.get_logger(__name__)


class RuntimeAgentStatus(str, Enum):
    """运行时视角的 Agent 状态枚举"""

    REGISTERED = "registered"
    RUNNING = "running"
    STOPPED = "stopped"
    ZOMBIE = "zombie"
    FAILED = "failed"


class AgentRuntimeConfig(BaseModel):
    """AgentRuntime 配置模型"""

    heartbeat_interval: float = Field(default=30.0, description="心跳间隔（秒）")
    heartbeat_timeout: float = Field(
        default=90.0, description="心跳超时（秒），超过视为僵尸"
    )
    max_restart_attempts: int = Field(default=3, description="崩溃/僵尸自动重启的最大重试次数")
    zombie_check_interval: float = Field(default=60.0, description="僵尸检测轮询间隔（秒）")


class AgentRuntimeInfo(BaseModel):
    """运行时中单个 Agent 的状态信息"""

    agent_id: str = Field(description="Agent 唯一标识")
    status: RuntimeAgentStatus = Field(description="运行时状态")
    last_heartbeat: float | None = Field(default=None, description="最近心跳时间戳")
    restart_count: int = Field(default=0, description="已自动重启次数")


class _AgentEntry:
    """运行时内部的 Agent 登记项"""

    def __init__(self, agent: BaseAgent) -> None:
        self.agent = agent
        self.status = RuntimeAgentStatus.REGISTERED
        self.last_heartbeat: float | None = None
        self.restart_count = 0


class AgentRuntime:
    """Agent 生命周期容器

    管理 Agent 的注册、启动、停止与重启；通过心跳检测识别僵尸 Agent 并自动回收
    重启；崩溃时自动重启，超过最大重试次数后置为 failed。
    """

    def __init__(
        self,
        config: AgentRuntimeConfig | None = None,
        state_store: AgentStateStore | None = None,
        context: RuntimeContext | None = None,
    ) -> None:
        self._config = config or AgentRuntimeConfig()
        self._state_store = state_store
        self._context = context
        self._entries: dict[str, _AgentEntry] = {}
        self._monitor_task: asyncio.Task[None] | None = None
        self._monitor_wakeup = asyncio.Event()
        self._logger = logger.bind(component="AgentRuntime")

    @property
    def config(self) -> AgentRuntimeConfig:
        """获取运行时配置"""
        return self._config

    def register(self, agent: BaseAgent) -> None:
        """注册 Agent 到运行时"""
        if agent.agent_id in self._entries:
            raise ValueError(f"Agent 已注册: {agent.agent_id}")
        self._entries[agent.agent_id] = _AgentEntry(agent)
        if self._context is not None:
            agent.runtime_context = self._context
        self._logger.info("注册 Agent", agent_id=agent.agent_id)

    def unregister(self, agent_id: str) -> None:
        """从运行时注销 Agent"""
        if agent_id in self._entries:
            del self._entries[agent_id]
            self._logger.info("注销 Agent", agent_id=agent_id)

    async def start(self, agent_id: str | None = None) -> None:
        """启动指定 Agent；agent_id 为 None 时启动全部已注册 Agent"""
        for entry in self._select_entries(agent_id):
            await self._start_entry(entry)

    async def stop(self, agent_id: str | None = None) -> None:
        """优雅停止指定 Agent；agent_id 为 None 时依次停止全部 Agent"""
        for entry in self._select_entries(agent_id):
            await self._stop_entry(entry)

    async def restart(self, agent_id: str) -> None:
        """重启指定 Agent"""
        entry = self._get_entry(agent_id)
        self._logger.info("重启 Agent", agent_id=agent_id)
        await self._stop_entry(entry)
        await self._start_entry(entry)

    def heartbeat(self, agent_id: str) -> None:
        """Agent 上报心跳"""
        entry = self._get_entry(agent_id)
        entry.last_heartbeat = time.time()

    async def check_zombies(self) -> list[str]:
        """检测心跳超时的僵尸 Agent 并回收（自动重启），返回被判定为僵尸的 Agent ID 列表"""
        now = time.time()
        zombies: list[str] = []
        for entry in self._entries.values():
            if entry.status is not RuntimeAgentStatus.RUNNING:
                continue
            if entry.last_heartbeat is None:
                continue
            if now - entry.last_heartbeat > self._config.heartbeat_timeout:
                entry.status = RuntimeAgentStatus.ZOMBIE
                zombies.append(entry.agent.agent_id)
                self._logger.warning(
                    "检测到僵尸 Agent",
                    agent_id=entry.agent.agent_id,
                    last_heartbeat=entry.last_heartbeat,
                )
                await self._attempt_restart(entry, reason="heartbeat_timeout")
        return zombies

    async def report_crash(self, agent_id: str, error: str | None = None) -> None:
        """上报 Agent 崩溃，触发自动重启；超过最大重试次数后置为 failed"""
        entry = self._get_entry(agent_id)
        self._logger.warning("Agent 崩溃", agent_id=agent_id, error=error)
        await self._attempt_restart(entry, reason="crash")

    def get_info(self, agent_id: str) -> AgentRuntimeInfo:
        """获取指定 Agent 的运行时状态信息"""
        entry = self._get_entry(agent_id)
        return AgentRuntimeInfo(
            agent_id=entry.agent.agent_id,
            status=entry.status,
            last_heartbeat=entry.last_heartbeat,
            restart_count=entry.restart_count,
        )

    def list_agents(self) -> list[AgentRuntimeInfo]:
        """列出全部已注册 Agent 的运行时状态信息"""
        return [self.get_info(agent_id) for agent_id in self._entries]

    async def start_monitoring(self) -> None:
        """启动后台僵尸检测任务（事件唤醒 + 轮询兜底混合模式）"""
        if self._monitor_task is not None and not self._monitor_task.done():
            return
        self._monitor_wakeup.clear()
        self._monitor_task = asyncio.create_task(self._monitor_loop())
        self._logger.info("启动僵尸检测轮询", interval=self._config.zombie_check_interval)

    async def stop_monitoring(self) -> None:
        """停止后台僵尸检测轮询任务"""
        if self._monitor_task is not None:
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
            self._monitor_task = None
            self._logger.info("停止僵尸检测轮询")

    def wake_monitor(self) -> None:
        """立即唤醒僵尸检测循环（无需等待轮询间隔）"""
        self._monitor_wakeup.set()

    async def snapshot(self, agent_id: str, state: dict[str, object] | None = None) -> None:
        """保存指定 Agent 的状态快照（需配置 state_store）"""
        if self._state_store is None:
            self._logger.warning("未配置状态存储，跳过快照", agent_id=agent_id)
            return
        entry = self._get_entry(agent_id)
        snapshot = AgentStateSnapshot(
            agent_id=agent_id,
            status=entry.status.value,
            state=dict(state or {}),
        )
        await self._state_store.save(snapshot)

    async def restore(self, agent_id: str) -> AgentStateSnapshot | None:
        """恢复指定 Agent 的状态快照（需配置 state_store）"""
        if self._state_store is None:
            self._logger.warning("未配置状态存储，无法恢复", agent_id=agent_id)
            return None
        snapshot = await self._state_store.load(agent_id)
        if snapshot is not None:
            self._logger.info("恢复状态快照", agent_id=agent_id, status=snapshot.status)
        return snapshot

    def _get_entry(self, agent_id: str) -> _AgentEntry:
        """获取登记项，不存在时抛出 KeyError"""
        entry = self._entries.get(agent_id)
        if entry is None:
            raise KeyError(f"Agent 未注册: {agent_id}")
        return entry

    def _select_entries(self, agent_id: str | None) -> list[_AgentEntry]:
        """选择操作目标登记项"""
        if agent_id is not None:
            return [self._get_entry(agent_id)]
        return list(self._entries.values())

    async def _start_entry(self, entry: _AgentEntry) -> None:
        """启动单个 Agent：注入上下文、初始化、调用 on_start、记录心跳"""
        agent = entry.agent
        if self._context is not None and agent.runtime_context is None:
            agent.runtime_context = self._context
        await agent.initialize()
        await agent.on_start()
        entry.status = RuntimeAgentStatus.RUNNING
        entry.last_heartbeat = time.time()
        self._logger.info("Agent 已启动", agent_id=agent.agent_id)

    async def _stop_entry(self, entry: _AgentEntry) -> None:
        """优雅停止单个 Agent：调用 on_stop 钩子后关闭"""
        agent = entry.agent
        try:
            await agent.on_stop()
        except Exception as e:
            self._logger.warning("on_stop 钩子执行失败", agent_id=agent.agent_id, error=str(e))
        await agent.shutdown()
        entry.status = RuntimeAgentStatus.STOPPED
        self._logger.info("Agent 已停止", agent_id=agent.agent_id)

    async def _attempt_restart(self, entry: _AgentEntry, reason: str) -> None:
        """尝试自动重启，超过最大重试次数后置为 failed"""
        agent_id = entry.agent.agent_id
        if entry.restart_count >= self._config.max_restart_attempts:
            entry.status = RuntimeAgentStatus.FAILED
            self._logger.error(
                "超过最大重启次数，Agent 置为 failed",
                agent_id=agent_id,
                restart_count=entry.restart_count,
                reason=reason,
            )
            return
        entry.restart_count += 1
        self._logger.info(
            "自动重启 Agent",
            agent_id=agent_id,
            restart_count=entry.restart_count,
            reason=reason,
        )
        await self._stop_entry(entry)
        await self._start_entry(entry)

    async def _monitor_loop(self) -> None:
        """后台僵尸检测循环：事件唤醒 + 轮询兜底混合模式"""
        while True:
            try:
                await asyncio.wait_for(
                    self._monitor_wakeup.wait(),
                    timeout=self._config.zombie_check_interval,
                )
            except asyncio.TimeoutError:
                pass
            self._monitor_wakeup.clear()
            await self.check_zombies()


def create_agent_runtime(
    config: AgentRuntimeConfig | None = None,
    state_store: AgentStateStore | None = None,
    context: RuntimeContext | None = None,
) -> AgentRuntime:
    """AgentRuntime 工厂函数"""
    return AgentRuntime(config=config, state_store=state_store, context=context)
