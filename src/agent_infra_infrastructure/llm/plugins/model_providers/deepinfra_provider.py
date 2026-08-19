"""DeepInfra Provider 插件（HermesAgent v0.19.0 新增 Provider）

DeepInfra 提供 OpenAI 兼容的推理 API，并支持推理力度（reasoning_effort）
档位（如 max / ultra），可通过 LLMProviderConfig.reasoning_effort 透传。
"""
from agent_infra_infrastructure.llm.base import BaseLLMProvider
from agent_infra_infrastructure.llm.openai_provider import OpenAIProvider
from agent_infra_infrastructure.llm.plugins import ProviderProfile
from agent_infra_infrastructure.models import LLMProviderConfig

DEEPINFRA_BASE_URL = "https://api.deepinfra.com/v1/openai"
DEFAULT_MODELS = [
    "meta-llama/Meta-Llama-3-70B-Instruct",
    "deepseek-ai/DeepSeek-V3",
    "Qwen/Qwen2.5-72B-Instruct",
]


class DeepInfraProfile(ProviderProfile):
    """DeepInfra Provider 插件定义"""

    def name(self) -> str:
        return "deepinfra"

    def description(self) -> str:
        return "DeepInfra（OpenAI 兼容，支持 reasoning_effort max/ultra）"

    def supported_models(self) -> list[str]:
        return list(DEFAULT_MODELS)

    def default_config(self) -> dict:
        return {"base_url": DEEPINFRA_BASE_URL}

    def validate_config(self, config: LLMProviderConfig) -> bool:
        if not config.api_key:
            return False
        if config.base_url is None:
            config.base_url = DEEPINFRA_BASE_URL
        if config.model_name is None:
            config.model_name = DEFAULT_MODELS[0]
        return True

    def create_provider(self, config: LLMProviderConfig) -> BaseLLMProvider:
        if config.base_url is None:
            config.base_url = DEEPINFRA_BASE_URL
        if config.model_name is None:
            config.model_name = DEFAULT_MODELS[0]
        return OpenAIProvider(config)


# 插件注册入口（由 ProviderPluginRegistry.auto_discover 扫描加载）
PROFILE = DeepInfraProfile()
