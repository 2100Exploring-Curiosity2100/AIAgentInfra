from typing import Dict

import structlog

logger = structlog.get_logger(__name__)


class PrometheusExporter:
    """Prometheus指标导出器，暴露指标供Prometheus抓取"""

    def __init__(self, port: int = 9090):
        self._port = port
        self._counters: Dict[str, int] = {
            "agent_execution_counter": 0,
            "tool_call_counter": 0,
            "memory_operations_counter": 0,
            "rag_query_counter": 0,
        }
        self._histograms: Dict[str, list] = {
            "agent_execution_duration": [],
            "tool_call_duration": [],
        }
        self._started = False

    def increment_counter(self, name: str, value: int = 1, labels: Dict[str, str] = None) -> None:
        """增加计数器"""
        if name in self._counters:
            self._counters[name] += value
            logger.debug("计数器增加", name=name, value=value, total=self._counters[name])

    def observe_histogram(self, name: str, value: float) -> None:
        """记录直方图观测值"""
        if name in self._histograms:
            self._histograms[name].append(value)
            logger.debug("直方图记录", name=name, value=value)

    def get_metrics(self) -> str:
        """获取Prometheus格式的指标文本"""
        lines = []
        for name, value in self._counters.items():
            lines.append(f"# HELP {name} Total count")
            lines.append(f"# TYPE {name} counter")
            lines.append(f"{name} {value}")

        for name, values in self._histograms.items():
            if values:
                lines.append(f"# HELP {name} Duration observations")
                lines.append(f"# TYPE {name} histogram")
                lines.append(f"{name}_count {len(values)}")
                lines.append(f"{name}_sum {sum(values)}")
                lines.append(f"{name}_bucket {len(values)}")

        return "\n".join(lines)

    async def start(self) -> None:
        """启动Prometheus HTTP服务器（模拟）"""
        self._started = True
        logger.info("Prometheus导出器启动", port=self._port)

    async def stop(self) -> None:
        """停止Prometheus HTTP服务器"""
        self._started = False
        logger.info("Prometheus导出器停止")

    @property
    def counters(self) -> Dict[str, int]:
        """获取所有计数器"""
        return dict(self._counters)
