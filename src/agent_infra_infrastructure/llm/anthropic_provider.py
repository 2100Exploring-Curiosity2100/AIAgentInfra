from typing import Any, Dict, List

from ..models import LLMProviderConfig
from .base import BaseLLMProvider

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

        client_kwargs: Dict[str, Any] = {}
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

        response = await self._client.messages.create(
            model=self.model_name,
            max_tokens=max_tokens,
            temperature=temperature,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text if response.content else ""

    async def embed(self, text: str) -> List[float]:
        """Anthropic 不原生支持嵌入，返回模拟向量"""
        dimension = self.config.metadata.get("dimension", 1536)
        return [0.0] * dimension
