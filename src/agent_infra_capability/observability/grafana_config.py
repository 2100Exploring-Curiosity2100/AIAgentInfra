import json
from typing import Any, Dict

import structlog

logger = structlog.get_logger(__name__)


class GrafanaConfig:
    """Grafana仪表盘配置生成器"""

    def generate_dashboard(self, title: str = "AI Agent Infra - 能力层监控") -> Dict[str, Any]:
        """生成Grafana仪表盘JSON配置"""
        dashboard = {
            "dashboard": {
                "title": title,
                "tags": ["agent-infra", "capability"],
                "timezone": "browser",
                "panels": [
                    self._create_counter_panel(
                        title="Agent执行次数",
                        metric="agent_execution_counter",
                        grid_pos={"h": 8, "w": 12, "x": 0, "y": 0},
                    ),
                    self._create_counter_panel(
                        title="工具调用次数",
                        metric="tool_call_counter",
                        grid_pos={"h": 8, "w": 12, "x": 12, "y": 0},
                    ),
                    self._create_counter_panel(
                        title="记忆操作次数",
                        metric="memory_operations_counter",
                        grid_pos={"h": 8, "w": 12, "x": 0, "y": 8},
                    ),
                    self._create_counter_panel(
                        title="RAG查询次数",
                        metric="rag_query_counter",
                        grid_pos={"h": 8, "w": 12, "x": 12, "y": 8},
                    ),
                ],
                "refresh": "10s",
                "schemaVersion": 16,
                "version": 0,
            },
            "overwrite": True,
        }
        logger.info("Grafana仪表盘配置生成完成", title=title)
        return dashboard

    def to_json(self, title: str = "AI Agent Infra - 能力层监控") -> str:
        """将仪表盘配置转换为JSON字符串"""
        config = self.generate_dashboard(title)
        return json.dumps(config, indent=2, ensure_ascii=False)

    @staticmethod
    def _create_counter_panel(title: str, metric: str, grid_pos: Dict[str, int]) -> Dict[str, Any]:
        """创建计数器面板配置"""
        return {
            "title": title,
            "type": "stat",
            "gridPos": grid_pos,
            "targets": [
                {
                    "expr": metric,
                    "refId": "A",
                }
            ],
            "fieldConfig": {
                "defaults": {
                    "color": {"mode": "palette-classic"},
                    "mappings": [],
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [
                            {"color": "green", "value": None},
                            {"color": "yellow", "value": 100},
                            {"color": "red", "value": 500},
                        ],
                    },
                },
            },
        }
