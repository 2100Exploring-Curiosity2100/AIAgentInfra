import time
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

import structlog

from agent_infra_agent.config import AgentSettings
from agent_infra_agent.models import (
    AgentConfig,
    AgentContext,
    AgentResult,
    AgentStatus,
    AgentType,
    TaskDefinition,
)

if TYPE_CHECKING:
    from agent_infra_agent.runtime.context import RuntimeContext

logger = structlog.get_logger(__name__)


class BaseAgent(ABC):
    """Agent 基类，定义 Agent 的生命周期和核心接口"""

    def __init__(
        self,
        config: AgentConfig | None = None,
        settings: AgentSettings | None = None,
    ):
        self._config = config or AgentConfig(agent_type=self.agent_type)
        self._settings = settings or AgentSettings()
        self._status: AgentStatus = AgentStatus.IDLE
        self._context: AgentContext | None = None
        self._initialized: bool = False
        self._runtime_context: RuntimeContext | None = None
        self._logger = logger.bind(
            agent_id=self._config.agent_id, agent_type=self.agent_type.value
        )

    @property
    def agent_id(self) -> str:
        """获取 Agent 唯一标识"""
        return self._config.agent_id

    @property
    @abstractmethod
    def agent_type(self) -> AgentType:
        """获取 Agent 类型，子类必须实现"""
        ...

    @property
    def config(self) -> AgentConfig:
        """获取 Agent 配置"""
        return self._config

    @property
    def status(self) -> AgentStatus:
        """获取 Agent 当前状态"""
        return self._status

    @property
    def context(self) -> AgentContext | None:
        """获取 Agent 当前上下文"""
        return self._context

    @property
    def runtime_context(self) -> "RuntimeContext | None":
        """获取运行时执行上下文（由 AgentRuntime 注入，可选）"""
        return self._runtime_context

    @runtime_context.setter
    def runtime_context(self, value: "RuntimeContext | None") -> None:
        """设置运行时执行上下文"""
        self._runtime_context = value

    async def initialize(self) -> None:
        """初始化 Agent 资源"""
        self._status = AgentStatus.IDLE
        self._initialized = True
        self._logger.info("Agent 初始化完成")

    async def on_start(self) -> None:
        """生命周期钩子：Agent 启动时由运行时调用，默认空实现"""

    async def on_stop(self) -> None:
        """生命周期钩子：Agent 停止时由运行时调用，默认空实现"""

    async def execute(self, task: TaskDefinition) -> AgentResult:
        """执行任务，包含状态管理、超时和错误处理"""
        self._status = AgentStatus.RUNNING
        start_time = time.time()
        self._logger.info("开始执行任务", task_id=task.task_id, description=task.description)

        retries = 0
        last_error = None

        while retries <= self._config.max_retries:
            try:
                output = await self._process(task)
                duration_ms = int((time.time() - start_time) * 1000)
                self._status = AgentStatus.COMPLETED
                self._logger.info("任务执行完成", task_id=task.task_id, duration_ms=duration_ms)
                return AgentResult(
                    agent_id=self.agent_id,
                    task_id=task.task_id,
                    status=AgentStatus.COMPLETED,
                    output=output,
                    duration_ms=duration_ms,
                )
            except Exception as e:
                retries += 1
                last_error = str(e)
                self._logger.warning(
                    "任务执行失败，准备重试",
                    task_id=task.task_id,
                    error=last_error,
                    retry=retries,
                    max_retries=self._config.max_retries,
                )
                if retries > self._config.max_retries:
                    break

        duration_ms = int((time.time() - start_time) * 1000)
        self._status = AgentStatus.FAILED
        self._logger.error("任务最终执行失败", task_id=task.task_id, error=last_error)
        return AgentResult(
            agent_id=self.agent_id,
            task_id=task.task_id,
            status=AgentStatus.FAILED,
            error=last_error,
            duration_ms=duration_ms,
        )

    async def shutdown(self) -> None:
        """关闭 Agent，释放资源"""
        self._status = AgentStatus.IDLE
        self._context = None
        self._initialized = False
        self._logger.info("Agent 已关闭")

    @abstractmethod
    async def _process(self, task: TaskDefinition) -> Any:
        """实际的任务处理逻辑，子类必须实现"""
        ...

    def create_context(self, session_id: str, **kwargs: Any) -> AgentContext:
        """创建隔离的 Agent 上下文"""
        self._context = AgentContext(
            agent_id=self.agent_id,
            session_id=session_id,
            **kwargs,
        )
        self._logger.info(
            "创建新上下文", context_id=self._context.context_id, session_id=session_id
        )
        return self._context
