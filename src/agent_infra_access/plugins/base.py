from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class PluginType(str, Enum):
    """插件类型枚举"""
    CHANNEL = "channel"
    TOOL = "tool"
    SKILL = "skill"
    AGENT = "agent"


class PluginMetadata(BaseModel):
    """插件元数据"""
    name: str = Field(..., description="插件名称")
    version: str = Field(..., description="插件版本")
    description: str = Field(..., description="插件描述")
    plugin_type: PluginType = Field(..., description="插件类型")
    author: Optional[str] = Field(None, description="插件作者")
    dependencies: Dict[str, str] = Field(default_factory=dict, description="插件依赖")
    config_schema: Optional[Dict[str, Any]] = Field(None, description="配置schema")
    entry_point: Optional[str] = Field(None, description="入口点")


class BasePlugin(ABC):
    """插件基类

    所有插件必须继承此类并实现相应接口
    """

    def __init__(self):
        self._metadata: Optional[PluginMetadata] = None
        self._enabled: bool = False
        self._config: Dict[str, Any] = {}

    @property
    @abstractmethod
    def metadata(self) -> PluginMetadata:
        """获取插件元数据"""
        ...

    @property
    def enabled(self) -> bool:
        """插件是否启用"""
        return self._enabled

    @property
    def config(self) -> Dict[str, Any]:
        """插件配置"""
        return self._config

    @abstractmethod
    async def initialize(self, config: Dict[str, Any]) -> None:
        """初始化插件

        Args:
            config: 插件配置
        """
        ...

    @abstractmethod
    async def shutdown(self) -> None:
        """关闭插件，释放资源"""
        ...

    def enable(self) -> None:
        """启用插件"""
        self._enabled = True

    def disable(self) -> None:
        """禁用插件"""
        self._enabled = False

    def update_config(self, config: Dict[str, Any]) -> None:
        """更新插件配置

        Args:
            config: 新的配置
        """
        self._config.update(config)

    def validate_config(self, config: Dict[str, Any]) -> bool:
        """验证配置是否有效

        Args:
            config: 待验证的配置

        Returns:
            配置是否有效
        """
        schema = self.metadata.config_schema
        if not schema:
            return True

        required_fields = schema.get("required", [])
        for field in required_fields:
            if field not in config:
                return False
        return True
