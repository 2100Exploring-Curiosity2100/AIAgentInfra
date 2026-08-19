"""对话历史智能摘要中间件

灵感来源：DeepAgents v0.7.0 Smarter Conversation History Summarization
核心能力：在上下文溢出前自动压缩对话历史，保留关键信息

上游演进参考（v0.4 → v0.7.0）：
- v0.4.0：摘要时机移至模型节点，支持 ContextOverflowError 触发
- v0.7.0：允许覆盖默认中间件实例（如自定义 SummarizationMiddleware），
  默认提示词精简使单轮输入 token 由 5395 降至 1895
"""

import structlog

from agent_infra_access.models import Message, MessageRole

logger = structlog.get_logger(__name__)


class SummaryBackend:
    """摘要后端抽象

    支持不同的摘要存储后端（内存、LangGraph State、LangGraph Store 等）
    """

    async def save_summary(self, session_id: str, summary: str) -> None:
        """保存摘要"""
        raise NotImplementedError

    async def load_summary(self, session_id: str) -> str | None:
        """加载摘要"""
        raise NotImplementedError

    async def clear_summary(self, session_id: str) -> None:
        """清除摘要"""
        raise NotImplementedError


class InMemorySummaryBackend(SummaryBackend):
    """内存摘要后端"""

    def __init__(self):
        self._summaries: dict[str, str] = {}

    async def save_summary(self, session_id: str, summary: str) -> None:
        self._summaries[session_id] = summary

    async def load_summary(self, session_id: str) -> str | None:
        return self._summaries.get(session_id)

    async def clear_summary(self, session_id: str) -> None:
        self._summaries.pop(session_id, None)


class ConversationSummarizer:
    """对话历史智能摘要器

    核心策略：
    - 滑动窗口：保留最近 N 轮完整对话
    - 关键信息提取：从旧对话中提取关键决策、结论和上下文
    - 渐进式压缩：先压缩最旧的对话，逐步向新对话扩展
    - 角色感知：区分用户意图和助手回复的重要性
    """

    def __init__(
        self,
        max_recent_turns: int = 10,
        max_summary_chars: int = 2000,
        compression_threshold: float = 0.8,
        backend: SummaryBackend | None = None,
    ):
        self._max_recent_turns = max_recent_turns
        self._max_summary_chars = max_summary_chars
        self._compression_threshold = compression_threshold
        self._backend = backend or InMemorySummaryBackend()
        self._logger = logger.bind(component="ConversationSummarizer")

    async def should_compress(self, messages: list[Message], max_context: int = 100) -> bool:
        """判断是否需要压缩对话历史"""
        if len(messages) <= self._max_recent_turns:
            return False

        total_chars = sum(len(m.content) for m in messages)
        estimated_tokens = total_chars // 4
        return estimated_tokens > int(max_context * self._compression_threshold)

    async def compress(
        self,
        session_id: str,
        messages: list[Message],
    ) -> list[Message]:
        """压缩对话历史

        保留最近 N 轮完整对话，将旧对话压缩为摘要
        """
        if len(messages) <= self._max_recent_turns:
            return messages

        old_messages = messages[:-self._max_recent_turns]
        recent_messages = messages[-self._max_recent_turns:]

        existing_summary = await self._backend.load_summary(session_id)
        new_summary = await self._generate_summary(old_messages, existing_summary)

        await self._backend.save_summary(session_id, new_summary)

        summary_message = Message(
            session_id=session_id,
            role=MessageRole.SYSTEM,
            content=f"[对话历史摘要]\n{new_summary}",
            metadata={"type": "auto_summary", "compressed_count": len(old_messages)},
        )

        compressed = [summary_message] + recent_messages
        self._logger.info(
            "对话历史已压缩",
            session_id=session_id,
            original_count=len(messages),
            compressed_count=len(compressed),
            old_messages=len(old_messages),
        )
        return compressed

    async def _generate_summary(
        self,
        messages: list[Message],
        existing_summary: str | None = None,
    ) -> str:
        """生成对话摘要

        使用规则化摘要（无需 LLM 调用），提取关键信息
        """
        parts = []

        if existing_summary:
            parts.append(f"[历史摘要] {existing_summary}")

        user_intents = []
        assistant_decisions = []
        key_facts = []

        for msg in messages:
            if msg.role == MessageRole.USER:
                content = msg.content.strip()
                if len(content) > 200:
                    content = content[:200] + "..."
                user_intents.append(content)
            elif msg.role == MessageRole.ASSISTANT:
                content = msg.content.strip()
                if len(content) > 300:
                    content = content[:300] + "..."
                assistant_decisions.append(content)
            elif msg.role == MessageRole.SYSTEM:
                key_facts.append(msg.content.strip()[:200])

        if key_facts:
            parts.append(f"[系统上下文] {'; '.join(key_facts[-3:])}")

        if user_intents:
            recent_intents = user_intents[-5:]
            parts.append(f"[用户意图] {'; '.join(recent_intents)}")

        if assistant_decisions:
            recent_decisions = assistant_decisions[-5:]
            parts.append(f"[助手回复] {'; '.join(recent_decisions)}")

        summary = "\n".join(parts)

        if len(summary) > self._max_summary_chars:
            summary = summary[:self._max_summary_chars] + "...[已截断]"

        return summary

    async def get_summary(self, session_id: str) -> str | None:
        """获取会话摘要"""
        return await self._backend.load_summary(session_id)

    async def clear(self, session_id: str) -> None:
        """清除会话摘要"""
        await self._backend.clear_summary(session_id)


class SummarizationMiddleware:
    """对话摘要中间件

    集成到消息处理管线中，在上下文溢出前自动压缩
    """

    def __init__(
        self,
        summarizer: ConversationSummarizer | None = None,
        max_context_messages: int = 100,
    ):
        self._summarizer = summarizer or ConversationSummarizer()
        self._max_context_messages = max_context_messages
        self._logger = logger.bind(component="SummarizationMiddleware")

    async def process_messages(
        self,
        session_id: str,
        messages: list[Message],
    ) -> list[Message]:
        """处理消息列表，必要时压缩"""
        if await self._summarizer.should_compress(messages, self._max_context_messages):
            return await self._summarizer.compress(session_id, messages)
        return messages
