"""LLM Provider 插件化架构

灵感来源：HermesAgent v0.20.3 ProviderProfile ABC
核心能力：第三方 Provider 可通过插件方式接入，无需修改核心代码

上游演进参考（v0.13.0 → v0.20.3）：
- v0.18.0：新增 Google Vertex AI 提供商（OAuth 令牌自动刷新）
- v0.19.0：新增 Fireworks / DeepInfra 提供商，支持推理力度 max/ultra 档
"""
from abc import ABC, abstractmethod
from typing import Any

import structlog

from agent_infra_infrastructure.llm.base import BaseLLMProvider
from agent_infra_infrastructure.models import LLMProviderConfig

logger = structlog.get_logger(__name__)


class ProviderProfile(ABC):
    """Provider 插件抽象基类

    第三方 LLM Provider 通过实现此接口接入系统，
    无需修改核心代码，只需在 plugins/model-providers/ 目录下添加实现
    """

    @abstractmethod
    def name(self) -> str:
        """Provider 唯一名称"""
        ...

    @abstractmethod
    def description(self) -> str:
        """Provider 描述"""
        ...

    @abstractmethod
    def create_provider(self, config: LLMProviderConfig) -> BaseLLMProvider:
        """根据配置创建 Provider 实例"""
        ...

    def supported_models(self) -> list[str]:
        """返回支持的模型列表（可选实现）"""
        return []

    def validate_config(self, config: LLMProviderConfig) -> bool:
        """验证配置是否有效（可选实现）"""
        return True

    def default_config(self) -> dict[str, Any]:
        """返回默认配置（可选实现）"""
        return {}


class ProviderPluginRegistry:
    """Provider 插件注册表

    管理所有第三方 Provider 插件的注册和查找
    """

    def __init__(self):
        self._profiles: dict[str, ProviderProfile] = {}
        self._logger = logger.bind(component="ProviderPluginRegistry")

    def register(self, profile: ProviderProfile) -> None:
        """注册 Provider 插件"""
        name = profile.name()
        if name in self._profiles:
            self._logger.warning("Provider 插件已存在，将被覆盖", name=name)
        self._profiles[name] = profile
        self._logger.info(
            "注册 Provider 插件",
            name=name,
            description=profile.description(),
        )

    def unregister(self, name: str) -> bool:
        """注销 Provider 插件"""
        if name in self._profiles:
            del self._profiles[name]
            self._logger.info("注销 Provider 插件", name=name)
            return True
        return False

    def get_profile(self, name: str) -> ProviderProfile | None:
        """获取 Provider 插件"""
        return self._profiles.get(name)

    def create_provider(
        self,
        name: str,
        config: LLMProviderConfig,
    ) -> BaseLLMProvider | None:
        """通过插件名创建 Provider 实例"""
        profile = self._profiles.get(name)
        if profile is None:
            self._logger.error("未找到 Provider 插件", name=name)
            return None

        if not profile.validate_config(config):
            self._logger.error("Provider 配置验证失败", name=name)
            return None

        return profile.create_provider(config)

    def list_providers(self) -> list[dict[str, Any]]:
        """列出所有已注册的 Provider 插件"""
        return [
            {
                "name": p.name(),
                "description": p.description(),
                "supported_models": p.supported_models(),
            }
            for p in self._profiles.values()
        ]

    def auto_discover(self) -> int:
        """自动发现并注册 Provider 插件

        扫描 plugins/model-providers/ 目录下的模块
        """
        discovered = 0
        try:
            import importlib
            import pkgutil

            import agent_infra_infrastructure.llm.plugins.model_providers as pkg

            for importer, modname, ispkg in pkgutil.iter_modules(pkg.__path__):
                try:
                    module = importlib.import_module(
                        f"agent_infra_infrastructure.llm.plugins.model_providers.{modname}"
                    )
                    if hasattr(module, "PROFILE"):
                        profile = module.PROFILE
                        if isinstance(profile, ProviderProfile):
                            self.register(profile)
                            discovered += 1
                except Exception as e:
                    self._logger.warning(
                        "加载 Provider 插件失败",
                        module=modname,
                        error=str(e),
                    )
        except Exception as e:
            self._logger.warning("自动发现 Provider 插件失败", error=str(e))

        self._logger.info("Provider 插件自动发现完成", discovered=discovered)
        return discovered
