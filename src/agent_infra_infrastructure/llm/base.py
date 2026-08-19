from abc import ABC, abstractmethod
from typing import Any

# 支持 reasoning_effort 推理力度的模型前缀（OpenAI o-series / 兼容推理模型）
_REASONING_MODEL_PREFIXES = ("o1", "o3", "o4", "o1-", "o3-", "o4-", "reasoning-")


class BaseLLMProvider(ABC):
    """LLM 提供者抽象基类"""

    def __init__(self, provider_name: str, model_name: str, **kwargs: Any) -> None:
        self.provider_name = provider_name
        self.model_name = model_name

    @staticmethod
    def supports_reasoning_effort(model_name: str) -> bool:
        """判断指定模型是否支持 reasoning_effort 推理力度参数

        标准 OpenAI 接口仅 o-series 等推理模型支持该参数，对普通模型
        （如 gpt-4、gpt-3.5）传入会直接 API 报错。子类透传前应调用本方法校验。
        """
        if not model_name:
            return False
        name = model_name.lower()
        return any(name.startswith(prefix) for prefix in _REASONING_MODEL_PREFIXES)

    @abstractmethod
    async def generate(self, prompt: str, **kwargs: Any) -> str:
        """生成文本"""
        pass

    @abstractmethod
    async def embed(self, text: str) -> list[float]:
        """生成文本嵌入向量"""
        pass
