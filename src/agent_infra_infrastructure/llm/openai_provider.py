from typing import Any

import structlog

from ..models import LLMProviderConfig
from .base import BaseLLMProvider

logger = structlog.get_logger(__name__)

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

        client_kwargs: dict[str, Any] = {}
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
        # 推理力度（HermesAgent v0.19 特性）：优先取调用级覆盖，否则用配置默认
        reasoning_effort = kwargs.get("reasoning_effort", self.config.reasoning_effort)

        request_kwargs: dict[str, Any] = {
            "model": self.model_name,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        # 仅当显式指定、且当前模型支持推理力度时才透传，避免对不支持的模型 API 报错
        if reasoning_effort is not None and self.supports_reasoning_effort(self.model_name):
            request_kwargs["reasoning_effort"] = reasoning_effort
        elif reasoning_effort is not None:
            self._logger.warning(
                "模型不支持 reasoning_effort，已忽略该参数",
                model=self.model_name,
                reasoning_effort=reasoning_effort,
            )

        response = await self._client.chat.completions.create(**request_kwargs)
        return response.choices[0].message.content or ""

    async def embed(self, text: str) -> list[float]:
        """使用 OpenAI 生成嵌入向量"""
        if not _OPENAI_AVAILABLE or self._client is None:
            return [0.0] * self.config.metadata.get("dimension", 1536)

        response = await self._client.embeddings.create(
            model=self.config.metadata.get("embedding_model", "text-embedding-ada-002"),
            input=text,
        )
        return response.data[0].embedding
