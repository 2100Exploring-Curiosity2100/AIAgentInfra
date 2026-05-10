from typing import Any, Dict, List

from ..models import LLMProviderConfig
from .base import BaseLLMProvider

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
        client_kwargs: Dict[str, Any] = {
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

        response = await self._client.chat.completions.create(
            model=self.model_name,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return response.choices[0].message.content or ""

    async def embed(self, text: str) -> List[float]:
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
