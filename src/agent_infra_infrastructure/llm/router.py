import asyncio
import math
import time
from typing import Any

import structlog

from ..llm_ops.cost_optimizer import CostAwareSelector
from ..models import LLMProviderConfig, LLMRouterConfig
from .anthropic_provider import AnthropicProvider
from .base import BaseLLMProvider
from .local_provider import LocalProvider
from .openai_provider import OpenAIProvider

logger = structlog.stdlib.get_logger(__name__)

_PROVIDER_MAP: dict[str, type] = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "local": LocalProvider,
}


DEFAULT_COMPLEXITY = 0.5


class LLMRouter:
    """LLM 路由器，支持多种路由策略和故障回退

    v0.2.0 新增：Provider 插件化架构（HermesAgent v0.20.3）
    第三方 Provider 可通过 ProviderPluginRegistry 注册

    可选高并发能力（默认关闭，不传参行为不变）：
    - max_concurrency：简易限流，启用后用 asyncio.Semaphore 限制并发调用数
    - circuit_breaker_threshold：简易熔断，连续失败达到阈值后对该提供者短路，
      直接走回退提供者（复用现有降级链），成功后重置计数
    """

    def __init__(
        self,
        config: LLMRouterConfig,
        plugin_registry: Any | None = None,
        cost_selector: CostAwareSelector | None = None,
        max_concurrency: int | None = None,
        circuit_breaker_threshold: int | None = None,
    ) -> None:
        self.config = config
        self._providers: dict[str, BaseLLMProvider] = {}
        self._latency_map: dict[str, float] = {}
        self._round_robin_index: int = 0
        self._plugin_registry = plugin_registry
        self._cost_selector = cost_selector
        self._semaphore: asyncio.Semaphore | None = (
            asyncio.Semaphore(max_concurrency) if max_concurrency else None
        )
        self._circuit_breaker_threshold = circuit_breaker_threshold
        self._failure_counts: dict[str, int] = {}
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

    def _create_provider(self, config: LLMProviderConfig) -> BaseLLMProvider | None:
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

    def _select_provider(
        self, metadata: dict[str, Any] | None = None
    ) -> BaseLLMProvider | None:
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
        elif strategy == "cost_aware":
            provider = self._select_cost_aware(metadata)
            if provider:
                return provider
            # 未命中时回退默认策略
            return self._get_default_provider()

        return self._get_default_provider()

    def _select_cost_aware(self, metadata: dict[str, Any] | None) -> BaseLLMProvider | None:
        """成本感知策略：按请求复杂度选择匹配模型的提供者"""
        if self._cost_selector is None:
            return None
        complexity = self._resolve_complexity(metadata)
        tier_model = self._cost_selector.select(complexity)
        for provider_config in self.config.providers:
            if provider_config.model_name == tier_model.model_name:
                return self._providers.get(provider_config.provider_name)
        return None

    @staticmethod
    def _resolve_complexity(metadata: dict[str, Any] | None) -> float:
        """从元数据解析请求复杂度：非数值或非有限值回退默认值，结果 clamp 到 [0, 1]"""
        raw = (metadata or {}).get("complexity", DEFAULT_COMPLEXITY)
        try:
            complexity = float(raw)
        except (TypeError, ValueError):
            logger.warning(
                "complexity 元数据不是数值，回退为默认复杂度",
                complexity=repr(raw),
                default_complexity=DEFAULT_COMPLEXITY,
            )
            return DEFAULT_COMPLEXITY
        if not math.isfinite(complexity):
            logger.warning(
                "complexity 元数据为非有限数值，回退为默认复杂度",
                complexity=repr(raw),
                default_complexity=DEFAULT_COMPLEXITY,
            )
            return DEFAULT_COMPLEXITY
        if complexity < 0.0 or complexity > 1.0:
            logger.warning(
                "complexity 元数据越界，已截取到 [0, 1] 区间",
                complexity=complexity,
            )
        return max(0.0, min(1.0, complexity))

    def _select_round_robin(self) -> BaseLLMProvider | None:
        """轮询策略选择提供者"""
        names = list(self._providers.keys())
        if not names:
            return None
        name = names[self._round_robin_index % len(names)]
        self._round_robin_index += 1
        return self._providers[name]

    def _select_priority(self) -> BaseLLMProvider | None:
        """优先级策略：选择默认提供者"""
        provider = self._get_default_provider()
        if provider:
            return provider
        names = list(self._providers.keys())
        return self._providers[names[0]] if names else None

    def _select_least_latency(self) -> BaseLLMProvider | None:
        """最低延迟策略：选择延迟最低的提供者"""
        if not self._latency_map:
            return self._get_default_provider()
        best_name = min(self._latency_map, key=self._latency_map.get)
        return self._providers.get(best_name)

    def _get_default_provider(self) -> BaseLLMProvider | None:
        """获取默认提供者"""
        return self._providers.get(self.config.default_provider)

    def _get_fallback_provider(self) -> BaseLLMProvider | None:
        """获取回退提供者"""
        if self.config.fallback_provider:
            return self._providers.get(self.config.fallback_provider)
        return None

    def _is_circuit_open(self, provider_name: str) -> bool:
        """判断提供者熔断器是否打开（连续失败达到阈值）"""
        if self._circuit_breaker_threshold is None:
            return False
        return self._failure_counts.get(provider_name, 0) >= self._circuit_breaker_threshold

    def _record_failure(self, provider_name: str) -> None:
        """记录提供者失败次数，达到阈值时熔断开启"""
        if self._circuit_breaker_threshold is None:
            return
        self._failure_counts[provider_name] = self._failure_counts.get(provider_name, 0) + 1
        if self._is_circuit_open(provider_name):
            logger.warning(
                "提供者连续失败达到熔断阈值，短路该提供者",
                provider=provider_name,
                failure_count=self._failure_counts[provider_name],
            )

    def _record_success(self, provider_name: str) -> None:
        """提供者调用成功，重置失败计数"""
        if self._circuit_breaker_threshold is None:
            return
        self._failure_counts[provider_name] = 0

    def _apply_circuit_breaker(self, provider: BaseLLMProvider) -> BaseLLMProvider:
        """熔断打开时直接切换到回退提供者（复用现有降级链）"""
        if not self._is_circuit_open(provider.provider_name):
            return provider
        fallback = self._get_fallback_provider()
        if fallback is not None and fallback.provider_name != provider.provider_name:
            logger.warning(
                "提供者熔断中，直接切换回退提供者",
                provider=provider.provider_name,
                fallback=fallback.provider_name,
            )
            return fallback
        return provider

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        """生成文本，支持故障回退（可选限流与熔断）"""
        if self._semaphore is not None:
            async with self._semaphore:
                return await self._generate_once(prompt, **kwargs)
        return await self._generate_once(prompt, **kwargs)

    async def _generate_once(self, prompt: str, **kwargs: Any) -> str:
        """单次生成调用：选择提供者、熔断短路、失败回退"""
        provider = self._select_provider(kwargs.get("metadata"))
        if not provider:
            return "[无可用 LLM 提供者]"
        provider = self._apply_circuit_breaker(provider)

        start_time = time.time()
        try:
            result = await provider.generate(prompt, **kwargs)
            elapsed = time.time() - start_time
            self._latency_map[provider.provider_name] = elapsed
            self._record_success(provider.provider_name)
            return result
        except Exception as e:
            self._record_failure(provider.provider_name)
            logger.warning(
                "LLM 提供者生成失败，尝试回退",
                provider=provider.provider_name,
                error=str(e),
            )
            fallback = self._get_fallback_provider()
            if fallback:
                try:
                    result = await fallback.generate(prompt, **kwargs)
                    self._record_success(fallback.provider_name)
                    return result
                except Exception as fallback_error:
                    self._record_failure(fallback.provider_name)
                    logger.error(
                        "回退提供者也失败",
                        provider=fallback.provider_name,
                        error=str(fallback_error),
                    )
            return f"[生成失败: {str(e)}]"

    async def embed(self, text: str) -> list[float]:
        """生成嵌入向量，支持故障回退（可选限流与熔断）"""
        if self._semaphore is not None:
            async with self._semaphore:
                return await self._embed_once(text)
        return await self._embed_once(text)

    async def _embed_once(self, text: str) -> list[float]:
        """单次嵌入调用：选择提供者、熔断短路、失败回退"""
        provider = self._select_provider()
        if not provider:
            return [0.0] * 1536
        provider = self._apply_circuit_breaker(provider)

        try:
            result = await provider.embed(text)
            self._record_success(provider.provider_name)
            return result
        except Exception as e:
            self._record_failure(provider.provider_name)
            logger.warning(
                "LLM 提供者嵌入失败，尝试回退",
                provider=provider.provider_name,
                error=str(e),
            )
            fallback = self._get_fallback_provider()
            if fallback:
                try:
                    result = await fallback.embed(text)
                    self._record_success(fallback.provider_name)
                    return result
                except Exception as fallback_error:
                    self._record_failure(fallback.provider_name)
                    logger.error(
                        "回退提供者嵌入也失败",
                        provider=fallback.provider_name,
                        error=str(fallback_error),
                    )
            return [0.0] * 1536
