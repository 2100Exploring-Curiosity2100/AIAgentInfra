import asyncio
from pathlib import Path
from typing import Any

import structlog

from .base import BasePlugin, PluginType
from .registry import PluginRegistry

logger = structlog.get_logger(__name__)


class PluginManager:
    """插件管理器

    负责插件的动态加载、初始化、启停管理
    """

    def __init__(self, plugin_dir: str | None = None):
        self._registry = PluginRegistry()
        self._plugin_dir = Path(plugin_dir) if plugin_dir else None
        self._loaders: dict[PluginType, Any] = {}
        self._lock = asyncio.Lock()

    @property
    def registry(self) -> PluginRegistry:
        """获取插件注册中心"""
        return self._registry

    def register_loader(self, plugin_type: PluginType, loader: Any) -> None:
        """注册插件类型加载器

        Args:
            plugin_type: 插件类型
            loader: 加载器
        """
        self._loaders[plugin_type] = loader

    async def load_plugin(
        self,
        name: str,
        plugin_type: PluginType,
        config: dict[str, Any] | None = None,
        **kwargs,
    ) -> BasePlugin | None:
        """加载插件

        Args:
            name: 插件名称
            plugin_type: 插件类型
            config: 插件配置
            **kwargs: 额外参数

        Returns:
            加载的插件实例
        """
        async with self._lock:
            if self._registry.is_registered(name):
                logger.warning("插件已存在，跳过加载", name=name)
                return self._registry.get(name)

            loader = self._loaders.get(plugin_type)
            if not loader:
                logger.error("未找到插件加载器", plugin_type=plugin_type)
                return None

            try:
                plugin = await loader(
                    name=name, plugin_type=plugin_type, config=config or {}, **kwargs
                )
                if plugin:
                    await self.initialize_plugin(plugin, config or {})
                    self._registry.register(plugin)
                    logger.info("插件加载成功", name=name, type=plugin_type)
                    return plugin
            except Exception as e:
                logger.error("插件加载失败", name=name, error=str(e))

            return None

    async def initialize_plugin(self, plugin: BasePlugin, config: dict[str, Any]) -> None:
        """初始化插件

        Args:
            plugin: 插件实例
            config: 插件配置
        """
        try:
            await plugin.initialize(config)
            plugin.enable()
            logger.info("插件初始化成功", name=plugin.metadata.name)
        except Exception as e:
            logger.error("插件初始化失败", name=plugin.metadata.name, error=str(e))
            raise

    async def shutdown_plugin(self, name: str) -> None:
        """关闭插件

        Args:
            name: 插件名称
        """
        plugin = self._registry.get(name)
        if not plugin:
            return

        try:
            await plugin.shutdown()
            plugin.disable()
            logger.info("插件已关闭", name=name)
        except Exception as e:
            logger.error("插件关闭失败", name=name, error=str(e))

    async def enable_plugin(self, name: str) -> bool:
        """启用插件

        Args:
            name: 插件名称

        Returns:
            是否成功
        """
        plugin = self._registry.get(name)
        if not plugin:
            logger.warning("插件不存在", name=name)
            return False

        if not plugin.enabled:
            plugin.enable()
            logger.info("插件已启用", name=name)
        return True

    async def disable_plugin(self, name: str) -> bool:
        """禁用插件

        Args:
            name: 插件名称

        Returns:
            是否成功
        """
        plugin = self._registry.get(name)
        if not plugin:
            logger.warning("插件不存在", name=name)
            return False

        if plugin.enabled:
            await self.shutdown_plugin(name)
            plugin.disable()
            logger.info("插件已禁用", name=name)
        return True

    async def reload_plugin(self, name: str) -> bool:
        """重新加载插件

        Args:
            name: 插件名称

        Returns:
            是否成功
        """
        plugin = self._registry.get(name)
        if not plugin:
            logger.warning("插件不存在，无法重载", name=name)
            return False

        config = plugin.config
        plugin_type = plugin.metadata.plugin_type

        await self.shutdown_plugin(name)
        self._registry.unregister(name)

        loaded = await self.load_plugin(name, plugin_type, config)
        return loaded is not None

    def list_plugins(self, plugin_type: PluginType | None = None) -> list[dict[str, Any]]:
        """列出插件信息

        Args:
            plugin_type: 插件类型过滤

        Returns:
            插件信息列表
        """
        names = self._registry.list(plugin_type)
        result = []
        for name in names:
            plugin = self._registry.get(name)
            if plugin:
                result.append({
                    "name": name,
                    "version": plugin.metadata.version,
                    "type": plugin.metadata.plugin_type.value,
                    "enabled": plugin.enabled,
                    "description": plugin.metadata.description,
                })
        return result

    async def load_plugins_from_dir(self) -> int:
        """从插件目录加载所有插件

        Returns:
            加载的插件数量
        """
        if not self._plugin_dir or not self._plugin_dir.exists():
            logger.warning("插件目录不存在", path=str(self._plugin_dir))
            return 0

        loaded_count = 0
        for plugin_path in self._plugin_dir.glob("*.py"):
            if plugin_path.name.startswith("_"):
                continue
            logger.debug("发现插件文件", path=str(plugin_path))

        return loaded_count

    async def shutdown_all(self) -> None:
        """关闭所有插件"""
        names = self._registry.list()
        for name in names:
            await self.shutdown_plugin(name)
        self._registry.clear()
        logger.info("所有插件已关闭")
