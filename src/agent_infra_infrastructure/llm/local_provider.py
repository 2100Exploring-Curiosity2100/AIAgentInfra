from typing import Any

import structlog

from ..models import LLMProviderConfig
from .base import BaseLLMProvider

logger = structlog.get_logger(__name__)

try:
    from openai import AsyncOpenAI
    _LOCAL_OPENAI_AVAILABLE = True
except ImportError:
    _LOCAL_OPENAI_AVAILABLE = False


class LocalProvider(BaseLLMProvider):
    """本地模型提供者，兼容 OpenAI API 格式（如 Ollama、vLLM）"""

    def __init__(self, config: LLMProviderConfig) -> None:
        super().__init__(
            provider_name=config.provider_name,
            model_name=config.model_name,
        )
        self.config = config
        self._client: Any = None

        if not _LOCAL_OPENAI_AVAILABLE:
            return

        base_url = config.base_url or "http://localhost:8000/v1"
        client_kwargs: dict[str, Any] = {
            "base_url": base_url,
            "api_key": config.api_key or "not-needed",
        }
        self._client = AsyncOpenAI(**client_kwargs)

    async def generate(self, prompt: str, **kwargs: Any) -> str:
        """使用本地模型生成文本"""
        if not _LOCAL_OPENAI_AVAILABLE or self._client is None:
            return f"[本地模型未安装] 模拟生成: {prompt[:50]}..."

        temperature = kwargs.get("temperature", self.config.temperature)
        max_tokens = kwargs.get("max_tokens", self.config.max_tokens)
        # 推理力度（HermesAgent v0.19 特性）：OpenAI 兼容格式本地模型（Ollama/vLLM）同样透传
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
            logger.warning(
                "模型不支持 reasoning_effort，已忽略该参数",
                model=self.model_name,
                reasoning_effort=reasoning_effort,
            )

        response = await self._client.chat.completions.create(**request_kwargs)
        return response.choices[0].message.content or ""

    async def embed(self, text: str) -> list[float]:
        """使用本地模型生成嵌入向量"""
        if not _LOCAL_OPENAI_AVAILABLE or self._client is None:
            return [0.0] * self.config.metadata.get("dimension", 1536)

        embedding_model = self.config.metadata.get("embedding_model", self.model_name)
        try:
            response = await self._client.embeddings.create(
                model=embedding_model,
                input=text,
            )
            return response.data[0].embedding
        except Exception:
            dimension = self.config.metadata.get("dimension", 1536)
            return [0.0] * dimension
