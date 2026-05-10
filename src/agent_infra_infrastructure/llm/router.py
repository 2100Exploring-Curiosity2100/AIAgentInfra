import time
from typing import Any, Dict, List, Optional

import structlog

from ..models import LLMProviderConfig, LLMRouterConfig
from .base import BaseLLMProvider
from .openai_provider import OpenAIProvider
from .anthropic_provider import AnthropicProvider
from .local_provider import LocalProvider

logger = structlog.stdlib.get_logger(__name__)

_PROVIDER_MAP: Dict[str, type] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "local": LocalProvider,
}


class LLMRouter:
    """LLM 路由器，支持多种路由策略和故障回退

    v0.2.0 新增：Provider 插件化架构（HermesAgent v0.13.0）
    第三方 Provider 可通过 ProviderPluginRegistry 注册
    """

    def __init__(self, config: LLMRouterConfig, plugin_registry: Optional[Any] = None) -> None:
        self.config = config
        self._providers: Dict[str, BaseLLMProvider] = {}
        self._latency_map: Dict[str, float] = {}
        self._round_robin_index: int = 0
        self._plugin_registry = plugin_registry
        self._init_providers()

    def _init_providers(self) -> None:
        """初始化所有配置的提供者"""
        for provider_config in self.config.providers:
            provider = self._create_provider(provider_config)
            if provider:
                self._providers[provider_config.provider_name] = provider
                self._latency_map[provider_config.provider_name] = 0.0
                logger.info(
                    "已初始化 LLM 提供者",
                    provider=provider_config.provider_name,
                    model=provider_config.model_name,
                )

    def _create_provider(self, config: LLMProviderConfig) -> Optional[BaseLLMProvider]:
        """根据配置创建提供者实例，优先使用插件注册表"""
        provider_type = config.metadata.get("type", config.provider_name.split("-")[0]).lower()

        if self._plugin_registry:
            provider = self._plugin_registry.create_provider(provider_type, config)
            if provider:
                return provider

        provider_class = _PROVIDER_MAP.get(provider_type)
        if provider_class:
            return provider_class(config)
        logger.warning("未知的提供者类型", provider_type=provider_type)
        return None

    def _select_provider(self) -> Optional[BaseLLMProvider]:
        """根据路由策略选择提供者"""
        if not self._providers:
            return None

        strategy = self.config.routing_strategy

        if strategy == "round_robin":
            return self._select_round_robin()
        elif strategy == "priority":
            return self._select_priority()
        elif strategy == "least_latency":
            return self._select_least_latency()

        return self._get_default_provider()

    def _select_round_robin(self) -> Optional[BaseLLMProvider]:
        """轮询策略选择提供者"""
        names = list(self._providers.keys())
        if not names:
            return None
        name = names[self._round_robin_index % len(names)]
        self._round_robin_index += 1
        return self._providers[name]

    def _select_priority(self) -> Optional[BaseLLMProvider]:
        """优先级策略：选择默认提供者"""
        provider = self._get_default_provider()
        if provider:
            return provider
        names = list(self._providers.keys())
        return self._providers[names[0]] if names else None

    def _select_least_latency(self) -> Optional[BaseLLMProvider]:
        """最低延迟策略：选择延迟最低的提供者"""
        if not self._latency_map:
            return self._get_default_provider()
        best_name = min(self._latency_map, key=self._latency_map.get)
        return self._providers.get(best_name)

    def _get_default_provider(self) -> Optional[BaseLLMProvider]:
        """获取默认提供者"""
        return self._providers.get(self.config.default_provider)

    def _get_fallback_provider(self) -> Optional[BaseLLMProvider]:
        """获取回退提供者"""
        if self.config.fallback_provider:
            return self._providers.get(self.config.fallback_provider)
        return None

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        """生成文本，支持故障回退"""
        provider = self._select_provider()
        if not provider:
            return "[无可用 LLM 提供者]"

        start_time = time.time()
        try:
            result = await provider.generate(prompt, **kwargs)
            elapsed = time.time() - start_time
            self._latency_map[provider.provider_name] = elapsed
            return result
        except Exception as e:
            logger.warning(
                "LLM 提供者生成失败，尝试回退",
                provider=provider.provider_name,
                error=str(e),
            )
            fallback = self._get_fallback_provider()
            if fallback:
                try:
                    return await fallback.generate(prompt, **kwargs)
                except Exception as fallback_error:
                    logger.error(
                        "回退提供者也失败",
                        provider=fallback.provider_name,
                        error=str(fallback_error),
                    )
            return f"[生成失败: {str(e)}]"

    async def embed(self, text: str) -> List[float]:
        """生成嵌入向量，支持故障回退"""
        provider = self._select_provider()
        if not provider:
            return [0.0] * 1536

        try:
            return await provider.embed(text)
        except Exception as e:
            logger.warning(
                "LLM 提供者嵌入失败，尝试回退",
                provider=provider.provider_name,
                error=str(e),
            )
            fallback = self._get_fallback_provider()
            if fallback:
                try:
                    return await fallback.embed(text)
                except Exception as fallback_error:
                    logger.error(
                        "回退提供者嵌入也失败",
                        provider=fallback.provider_name,
                        error=str(fallback_error),
                    )
            return [0.0] * 1536
