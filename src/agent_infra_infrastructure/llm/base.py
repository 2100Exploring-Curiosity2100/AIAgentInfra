from abc import ABC, abstractmethod
from typing import Any, Dict, List


class BaseLLMProvider(ABC):
    """LLM 提供者抽象基类"""

    def __init__(self, provider_name: str, model_name: str, **kwargs: Any) -> None:
        self.provider_name = provider_name
        self.model_name = model_name

    @abstractmethod
    async def generate(self, prompt: str, **kwargs: Any) -> str:
        """生成文本"""
        pass

    @abstractmethod
    async def embed(self, text: str) -> List[float]:
        """生成文本嵌入向量"""
        pass
