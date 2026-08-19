from typing import Any

import structlog

from ..models import LLMProviderConfig
from .base import BaseLLMProvider

logger = structlog.get_logger(__name__)

try:
    from anthropic import AsyncAnthropic
    _ANTHROPIC_AVAILABLE = True
except ImportError:
    _ANTHROPIC_AVAILABLE = False


class AnthropicProvider(BaseLLMProvider):
    """Anthropic LLM 提供者"""

    def __init__(self, config: LLMProviderConfig) -> None:
        super().__init__(
            provider_name=config.provider_name,
            model_name=config.model_name,
        )
        self.config = config
        self._client: Any = None

        if not _ANTHROPIC_AVAILABLE:
            return

        client_kwargs: dict[str, Any] = {}
        if config.api_key:
            client_kwargs["api_key"] = config.api_key
        if config.base_url:
            client_kwargs["base_url"] = config.base_url
        self._client = AsyncAnthropic(**client_kwargs)

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        """使用 Anthropic 生成文本"""
        if not _ANTHROPIC_AVAILABLE or self._client is None:
            return f"[Anthropic 未安装] 模拟生成: {prompt[:50]}..."

        temperature = kwargs.get("temperature", self.config.temperature)
        max_tokens = kwargs.get("max_tokens", self.config.max_tokens)
        # 推理力度（HermesAgent v0.19 特性）：通用档位映射到 Anthropic 的 thinking 预算
        reasoning_effort = kwargs.get("reasoning_effort", self.config.reasoning_effort)

        request_kwargs: dict[str, Any] = {
            "model": self.model_name,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": prompt}],
        }
        # Anthropic 无原生 reasoning_effort，仅保留 extra_body 透传，由兼容层处理
        if reasoning_effort is not None:
            request_kwargs["extra_body"] = {"reasoning_effort": reasoning_effort}
            logger.debug(
                "向 Anthropic 透传 reasoning_effort（extra_body）",
                model=self.model_name,
                reasoning_effort=reasoning_effort,
            )

        response = await self._client.messages.create(**request_kwargs)
        return response.content[0].text if response.content else ""

    async def embed(self, text: str) -> list[float]:
        """Anthropic 不原生支持嵌入，返回模拟向量"""
        dimension = self.config.metadata.get("dimension", 1536)
        return [0.0] * dimension
