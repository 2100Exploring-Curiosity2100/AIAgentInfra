import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import structlog

logger = structlog.get_logger(__name__)


class ELKAdapter:
    """ELK适配器，格式化结构化日志供Elasticsearch消费"""

    def __init__(self, elasticsearch_url: Optional[str] = None, index_prefix: str = "agent-infra-capability"):
        self._elasticsearch_url = elasticsearch_url
        self._index_prefix = index_prefix

    def format_log_entry(
        self,
        level: str,
        message: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """格式化日志条目为Elasticsearch兼容格式"""
        entry = {
            "@timestamp": datetime.now(timezone.utc).isoformat() + "Z",
            "@version": "1",
            "level": level.upper(),
            "message": message,
            "service": "agent-infra-capability",
            "logger_name": "capability",
        }
        if context:
            entry["context"] = context
        return entry

    def format_to_json(
        self,
        level: str,
        message: str,
        context: Optional[Dict[str, Any]] = None,
    ) -> str:
        """格式化日志条目为JSON字符串"""
        entry = self.format_log_entry(level, message, context)
        return json.dumps(entry, ensure_ascii=False, default=str)

    def format_bulk(
        self,
        entries: list[Dict[str, Any]],
    ) -> str:
        """格式化批量日志条目为Elasticsearch bulk API格式"""
        lines = []
        for entry in entries:
            index_line = json.dumps({
                "index": {
                    "_index": f"{self._index_prefix}-{datetime.now(timezone.utc).strftime('%Y.%m.%d')}",
                }
            })
            doc_line = json.dumps(entry, ensure_ascii=False, default=str)
            lines.append(index_line)
            lines.append(doc_line)
        return "\n".join(lines) + "\n"
