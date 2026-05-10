from typing import Any, Dict, List, Optional
from datetime import datetime, timezone

import structlog

logger = structlog.get_logger(__name__)


class SessionSearcher:
    """会话搜索器，支持关键词搜索历史会话记录

    参考 Hermes Agent 的 FTS5 会话搜索功能，
    提供跨会话的上下文检索能力
    """

    def __init__(self, max_records: int = 1000):
        self._records: List[Dict[str, Any]] = []
        self._max_records = max_records
        self._logger = logger.bind(component="SessionSearcher")

    async def record_session(
        self,
        session_id: str,
        agent_id: str,
        messages_summary: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """记录会话摘要"""
        record = {
            "session_id": session_id,
            "agent_id": agent_id,
            "messages_summary": messages_summary,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {},
        }
        self._records.append(record)

        # 超出上限时淘汰最旧记录
        if len(self._records) > self._max_records:
            self._records = self._records[-self._max_records:]

        self._logger.debug("会话已记录", session_id=session_id)

    async def search(
        self,
        query: str,
        agent_id: Optional[str] = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """搜索历史会话记录

        基于关键词匹配搜索会话摘要和元数据
        """
        lower_query = query.lower()
        query_words = set(lower_query.split())

        results = []
        for record in self._records:
            # Agent ID 过滤
            if agent_id and record.get("agent_id") != agent_id:
                continue

            # 关键词匹配
            summary = record.get("messages_summary", "").lower()
            metadata_str = str(record.get("metadata", "")).lower()

            match_score = 0.0
            for word in query_words:
                if len(word) < 2:
                    continue
                if word in summary:
                    match_score += 0.5
                if word in metadata_str:
                    match_score += 0.3

            if match_score > 0:
                results.append({
                    **record,
                    "match_score": match_score,
                })

        # 按匹配度排序
        results.sort(key=lambda x: x["match_score"], reverse=True)
        return results[:limit]

    async def get_recent(self, agent_id: Optional[str] = None, limit: int = 10) -> List[Dict[str, Any]]:
        """获取最近的会话记录"""
        records = self._records
        if agent_id:
            records = [r for r in records if r.get("agent_id") == agent_id]
        return records[-limit:]

    def get_stats(self) -> Dict[str, Any]:
        """获取搜索统计信息"""
        return {
            "total_records": len(self._records),
            "max_records": self._max_records,
        }
