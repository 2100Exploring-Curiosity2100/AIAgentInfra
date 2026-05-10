from typing import Any, Dict, List

from ..models import LLMProviderConfig
from .base import BaseLLMProvider

try:
    from openai import AsyncOpenAI
    _OPENAI_AVAILABLE = True
except ImportError:
    _OPENAI_AVAILABLE = False


class OpenAIProvider(BaseLLMProvider):
    """OpenAI LLM 提供者"""

    def __init__(self, config: LLMProviderConfig) -> None:
        super().__init__(
            provider_name=config.provider_name,
            model_name=config.model_name,
        )
        self.config = config
        self._client: Any = None

        if not _OPENAI_AVAILABLE:
            return

        client_kwargs: Dict[str, Any] = {}
        if config.api_key:
            client_kwargs["api_key"] = config.api_key
        if config.base_url:
            client_kwargs["base_url"] = config.base_url
        self._client = AsyncOpenAI(**client_kwargs)

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        """使用 OpenAI 生成文本"""
        if not _OPENAI_AVAILABLE or self._client is None:
            return f"[OpenAI 未安装] 模拟生成: {prompt[:50]}..."

        temperature = kwargs.get("temperature", self.config.temperature)
        max_tokens = kwargs.get("max_tokens", self.config.max_tokens)

        response = await self._client.chat.completions.create(
            model=self.model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content or ""

    async def embed(self, text: str) -> List[float]:
        """使用 OpenAI 生成嵌入向量"""
        if not _OPENAI_AVAILABLE or self._client is None:
            return [0.0] * self.config.metadata.get("dimension", 1536)

        response = await self._client.embeddings.create(
            model=self.config.metadata.get("embedding_model", "text-embedding-ada-002"),
            input=text,
        )
        return response.data[0].embedding
