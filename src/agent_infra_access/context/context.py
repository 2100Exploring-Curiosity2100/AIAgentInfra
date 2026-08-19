from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from agent_infra_access.models import ChannelType


class ContextData(BaseModel):
    """上下文数据模型"""
    session_id: str = Field(..., description="会话ID")
    channel_type: ChannelType = Field(..., description="渠道类型")
    user_id: str | None = Field(None, description="用户ID")
    user_name: str | None = Field(None, description="用户名")
    user_roles: list[str] = Field(default_factory=list, description="用户角色列表")
    metadata: dict[str, Any] = Field(default_factory=dict, description="额外元数据")
    created_at: datetime = Field(default_factory=datetime.now, description="创建时间")
    last_updated: datetime = Field(default_factory=datetime.now, description="最后更新时间")

    class Config:
        use_enum_values = True


class ExecutionContext:
    """执行上下文

    封装工具执行时的完整上下文信息，包括：
    - 会话信息
    - 渠道信息
    - 用户信息
    - 执行参数
    """

    def __init__(
        self,
        session_id: str,
        channel_type: ChannelType,
        user_id: str | None = None,
        user_name: str | None = None,
        user_roles: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ):
        self._data = ContextData(
            session_id=session_id,
            channel_type=channel_type,
            user_id=user_id,
            user_name=user_name,
            user_roles=user_roles or [],
            metadata=metadata or {},
        )
        self._tool_params: dict[str, Any] = {}
        self._execution_history: list[dict[str, Any]] = []

    @property
    def session_id(self) -> str:
        """获取会话ID"""
        return self._data.session_id

    @property
    def channel_type(self) -> ChannelType:
        """获取渠道类型"""
        return self._data.channel_type

    @property
    def user_id(self) -> str | None:
        """获取用户ID"""
        return self._data.user_id

    @property
    def user_name(self) -> str | None:
        """获取用户名"""
        return self._data.user_name

    @property
    def user_roles(self) -> list[str]:
        """获取用户角色列表"""
        return self._data.user_roles

    @property
    def metadata(self) -> dict[str, Any]:
        """获取元数据"""
        return self._data.metadata

    @property
    def data(self) -> ContextData:
        """获取完整上下文数据"""
        return self._data

    def get(self, key: str, default: Any = None) -> Any:
        """获取上下文值"""
        if hasattr(self._data, key):
            return getattr(self._data, key)
        return self._data.metadata.get(key, default)

    def set_metadata(self, key: str, value: Any) -> None:
        """设置元数据"""
        self._data.metadata[key] = value
        self._data.last_updated = datetime.now()

    def get_metadata(self, key: str, default: Any = None) -> Any:
        """获取元数据值"""
        return self._data.metadata.get(key, default)

    def set_tool_params(self, params: dict[str, Any]) -> None:
        """设置工具执行参数"""
        self._tool_params = params

    def get_tool_param(self, key: str, default: Any = None) -> Any:
        """获取工具参数"""
        return self._tool_params.get(key, default)

    def record_execution(self, tool_name: str, params: dict[str, Any], result: Any) -> None:
        """记录工具执行历史"""
        self._execution_history.append({
            "tool_name": tool_name,
            "params": params,
            "result": result,
            "timestamp": datetime.now().isoformat(),
        })

    def get_execution_history(self) -> list[dict[str, Any]]:
        """获取执行历史"""
        return self._execution_history.copy()

    def to_dict(self) -> dict[str, Any]:
        """转换为字典"""
        return {
            "session_id": self.session_id,
            "channel_type": (
                self.channel_type.value
                if isinstance(self.channel_type, Enum)
                else self.channel_type
            ),
            "user_id": self.user_id,
            "user_name": self.user_name,
            "user_roles": self.user_roles,
            "metadata": self._data.metadata,
            "created_at": self._data.created_at.isoformat(),
            "last_updated": self._data.last_updated.isoformat(),
        }

    def to_tool_context(self) -> dict[str, Any]:
        """转换为工具执行上下文格式

        将执行上下文转换为可供工具使用的字典格式，
        包含会话、渠道、用户等关键信息
        """
        return {
            "session_id": self.session_id,
            "channel": (
                self.channel_type.value
                if isinstance(self.channel_type, Enum)
                else self.channel_type
            ),
            "user": {
                "id": self.user_id,
                "name": self.user_name,
                "roles": self.user_roles,
            },
            "metadata": self._data.metadata,
            "tool_params": self._tool_params,
        }
