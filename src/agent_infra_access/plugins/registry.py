from typing import Any, Callable, Dict, List, Optional, Type
from pydantic import BaseModel

from .base import BasePlugin, PluginMetadata, PluginType


class PluginRegistration(BaseModel):
    """插件注册信息"""
    plugin: BasePlugin
    plugin_class: Type[BasePlugin]
    loader: Optional[Callable[..., BasePlugin]] = None
    
    model_config = {
        "arbitrary_types_allowed": True
    }


class PluginRegistry:
    """插件注册中心

    管理所有插件的注册、查询和加载
    """

    def __init__(self):
        self._plugins: Dict[str, BasePlugin] = {}
        self._registrations: Dict[str, PluginRegistration] = {}
        self._type_index: Dict[PluginType, List[str]] = {
            PluginType.CHANNEL: [],
            PluginType.TOOL: [],
            PluginType.SKILL: [],
            PluginType.AGENT: [],
        }

    def register(
        self,
        plugin: BasePlugin,
        plugin_class: Optional[Type[BasePlugin]] = None,
        loader: Optional[Callable[..., BasePlugin]] = None,
    ) -> None:
        """注册插件

        Args:
            plugin: 插件实例
            plugin_class: 插件类
            loader: 插件加载器
        """
        name = plugin.metadata.name

        if name in self._plugins:
            raise ValueError(f"插件已存在: {name}")

        self._plugins[name] = plugin
        self._registrations[name] = PluginRegistration(
            plugin=plugin,
            plugin_class=plugin_class or type(plugin),
            loader=loader,
        )

        plugin_type = plugin.metadata.plugin_type
        if plugin_type in self._type_index:
            self._type_index[plugin_type].append(name)

    def unregister(self, name: str) -> None:
        """注销插件

        Args:
            name: 插件名称
        """
        if name not in self._plugins:
            return

        plugin = self._plugins[name]
        plugin_type = plugin.metadata.plugin_type

        del self._plugins[name]
        del self._registrations[name]

        if plugin_type in self._type_index and name in self._type_index[plugin_type]:
            self._type_index[plugin_type].remove(name)

    def get(self, name: str) -> Optional[BasePlugin]:
        """获取插件

        Args:
            name: 插件名称

        Returns:
            插件实例
        """
        return self._plugins.get(name)

    def list(self, plugin_type: Optional[PluginType] = None) -> List[str]:
        """列出插件

        Args:
            plugin_type: 插件类型过滤

        Returns:
            插件名称列表
        """
        if plugin_type is None:
            return list(self._plugins.keys())
        return self._type_index.get(plugin_type, []).copy()

    def list_by_type(self, plugin_type: PluginType) -> List[BasePlugin]:
        """按类型列出插件实例

        Args:
            plugin_type: 插件类型

        Returns:
            插件实例列表
        """
        names = self._type_index.get(plugin_type, [])
        return [self._plugins[name] for name in names if name in self._plugins]

    def is_registered(self, name: str) -> bool:
        """检查插件是否已注册

        Args:
            name: 插件名称

        Returns:
            是否已注册
        """
        return name in self._plugins

    def get_metadata(self, name: str) -> Optional[PluginMetadata]:
        """获取插件元数据

        Args:
            name: 插件名称

        Returns:
            插件元数据
        """
        plugin = self._plugins.get(name)
        return plugin.metadata if plugin else None

    def create_instance(self, name: str, **kwargs) -> Optional[BasePlugin]:
        """创建插件实例

        Args:
            name: 插件名称
            **kwargs: 初始化参数

        Returns:
            插件实例
        """
        reg = self._registrations.get(name)
        if not reg or not reg.loader:
            return None

        return reg.loader(**kwargs)

    def clear(self) -> None:
        """清除所有插件"""
        self._plugins.clear()
        self._registrations.clear()
        for key in self._type_index:
            self._type_index[key].clear()
