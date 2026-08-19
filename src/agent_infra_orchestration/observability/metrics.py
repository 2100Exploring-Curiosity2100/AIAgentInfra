import os

from opentelemetry import metrics

# OTLP 导出开关（默认关闭，避免在无可观测收集器的环境持续报错）
# 可通过环境变量 OTEL_METRICS_ENABLED=true 开启，并通过
# OTEL_EXPORTER_OTLP_ENDPOINT 指定收集器端点
_OTLP_ENABLED = os.getenv("OTEL_METRICS_ENABLED", "false").lower() in ("1", "true", "yes")
_OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/v1/metrics")

meter = None
workflow_execution_counter = None
workflow_execution_duration = None
agent_task_counter = None
agent_cost_counter = None
agent_tokens_counter = None
node_error_counter = None
node_timeout_counter = None
# O5 业务路径指标
goal_set_counter = None
goal_completed_counter = None
goal_failed_counter = None
kanban_claim_counter = None
kanban_complete_counter = None
kanban_fail_counter = None
kanban_zombie_reclaim_counter = None
memory_recall_counter = None
memory_store_counter = None
memory_recall_error_counter = None
sandbox_execute_counter = None
sandbox_execute_error_counter = None
sandbox_execute_timeout_counter = None


def _init_metrics_provider():
    """惰性初始化指标 Provider

    避免模块导入即设置全局 MeterProvider（多进程 worker / 测试重复导入会触发
    "Overriding MeterProvider" 异常）。仅在未设置全局 provider 时安全初始化一次。
    """
    global meter, workflow_execution_counter, workflow_execution_duration
    global agent_task_counter, agent_cost_counter, agent_tokens_counter
    global node_error_counter, node_timeout_counter
    global goal_set_counter, goal_completed_counter, goal_failed_counter
    global kanban_claim_counter, kanban_complete_counter, kanban_fail_counter
    global kanban_zombie_reclaim_counter
    global memory_recall_counter, memory_store_counter, memory_recall_error_counter
    global sandbox_execute_counter, sandbox_execute_error_counter
    global sandbox_execute_timeout_counter

    if meter is not None:
        return

    try:
        # 若全局 provider 已被外部设置（如主程序/其他库），直接复用，避免覆盖
        existing = metrics.get_meter_provider()
        # 默认的 ProxyMeterProvider 表示尚未真正设置
        if getattr(existing, "__class__", None) and "ProxyMeterProvider" not in type(existing).__name__:
            _meter = metrics.get_meter(__name__)
        else:
            _meter = _create_provider_and_meter()
    except Exception:
        _meter = _create_provider_and_meter()

    meter = _meter
    workflow_execution_counter = meter.create_counter(
        "workflow.executions",
        description="Number of workflow executions",
        unit="1",
    )
    workflow_execution_duration = meter.create_histogram(
        "workflow.execution.duration",
        description="Duration of workflow executions",
        unit="ms",
    )
    agent_task_counter = meter.create_counter(
        "agent.tasks",
        description="Number of agent tasks executed",
        unit="1",
    )
    agent_cost_counter = meter.create_counter(
        "agent.cost.total",
        description="Total LLM cost of agent executions",
        unit="USD",
    )
    agent_tokens_counter = meter.create_counter(
        "agent.tokens.total",
        description="Total LLM tokens consumed by agent executions",
        unit="1",
    )
    node_error_counter = meter.create_counter(
        "workflow.node.errors",
        description="Number of node execution errors caught by error_handler",
        unit="1",
    )
    node_timeout_counter = meter.create_counter(
        "workflow.node.timeouts",
        description="Number of node execution timeouts",
        unit="1",
    )
    # O5 业务路径指标：目标管理
    goal_set_counter = meter.create_counter(
        "goal.set",
        description="Number of goals set",
        unit="1",
    )
    goal_completed_counter = meter.create_counter(
        "goal.completed",
        description="Number of goals completed",
        unit="1",
    )
    goal_failed_counter = meter.create_counter(
        "goal.failed",
        description="Number of goals failed",
        unit="1",
    )
    # O5 业务路径指标：Kanban 多代理协作
    kanban_claim_counter = meter.create_counter(
        "kanban.claim",
        description="Number of kanban tasks claimed by agents",
        unit="1",
    )
    kanban_complete_counter = meter.create_counter(
        "kanban.complete",
        description="Number of kanban tasks completed",
        unit="1",
    )
    kanban_fail_counter = meter.create_counter(
        "kanban.fail",
        description="Number of kanban tasks failed",
        unit="1",
    )
    kanban_zombie_reclaim_counter = meter.create_counter(
        "kanban.zombie.reclaim",
        description="Number of zombie kanban tasks reclaimed",
        unit="1",
    )
    # O5 业务路径指标：记忆系统
    memory_recall_counter = meter.create_counter(
        "memory.recall",
        description="Number of memory recall invocations",
        unit="1",
    )
    memory_store_counter = meter.create_counter(
        "memory.store",
        description="Number of memory items stored",
        unit="1",
    )
    memory_recall_error_counter = meter.create_counter(
        "memory.recall.error",
        description="Number of memory recall errors",
        unit="1",
    )
    # O5 业务路径指标：沙箱执行
    sandbox_execute_counter = meter.create_counter(
        "sandbox.execute",
        description="Number of sandbox command executions",
        unit="1",
    )
    sandbox_execute_error_counter = meter.create_counter(
        "sandbox.execute.error",
        description="Number of sandbox command execution errors",
        unit="1",
    )
    sandbox_execute_timeout_counter = meter.create_counter(
        "sandbox.execute.timeout",
        description="Number of sandbox command execution timeouts",
        unit="1",
    )


def _create_provider_and_meter():
    """创建并注册 OTLP MeterProvider（仅在开启开关时真正导出）"""
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource

    resource = Resource(attributes={
        "service.name": "agent-infra-orchestration",
        "service.version": "0.1.0",
    })
    if _OTLP_ENABLED:
        exporter = OTLPMetricExporter(endpoint=_OTLP_ENDPOINT)
        reader = PeriodicExportingMetricReader(exporter, export_interval_millis=10000)
        provider = MeterProvider(resource=resource, metric_readers=[reader])
    else:
        # 未启用 OTLP：使用无导出器的 provider，指标仅本地可用，避免持续报错
        provider = MeterProvider(resource=resource)
    metrics.set_meter_provider(provider)
    return metrics.get_meter(__name__)


def get_meter():
    """Get the global meter instance."""
    _init_metrics_provider()
    return meter


# Define common metrics 的访问函数（惰性初始化后调用）
def increment_workflow_execution_counter(workflow_name: str):
    """Increment the workflow execution counter."""
    _init_metrics_provider()
    workflow_execution_counter.add(1, {"workflow.name": workflow_name})


def record_workflow_execution_duration(workflow_name: str, duration_ms: float):
    """Record workflow execution duration."""
    _init_metrics_provider()
    workflow_execution_duration.record(duration_ms, {"workflow.name": workflow_name})


def increment_agent_task_counter(task_name: str):
    """Increment the agent task counter."""
    _init_metrics_provider()
    agent_task_counter.add(1, {"task.name": task_name})


def record_cost(cost: float, model: str) -> None:
    """Record LLM cost for a model."""
    _init_metrics_provider()
    agent_cost_counter.add(cost, {"model": model})


def record_tokens(count: int, model: str, token_type: str) -> None:
    """Record LLM token usage for a model (token_type: input/output)."""
    _init_metrics_provider()
    agent_tokens_counter.add(count, {"model": model, "token.type": token_type})


def increment_node_error_counter(node_name: str):
    """节点执行异常被兜底捕获计数（对齐 LangGraph v1.2 error_handler=）"""
    _init_metrics_provider()
    node_error_counter.add(1, {"node.name": node_name})


def record_node_timeout_counter(node_name: str):
    """节点执行超时计数（对齐 LangGraph v1.2 每节点 timeout=）"""
    _init_metrics_provider()
    node_timeout_counter.add(1, {"node.name": node_name})


# O5 业务路径指标访问函数
def increment_goal_set_counter():
    """目标被设置计数"""
    _init_metrics_provider()
    goal_set_counter.add(1)


def increment_goal_completed_counter():
    """目标完成计数"""
    _init_metrics_provider()
    goal_completed_counter.add(1)


def increment_goal_failed_counter():
    """目标失败计数"""
    _init_metrics_provider()
    goal_failed_counter.add(1)


def increment_kanban_claim_counter():
    """Kanban 任务被认领计数"""
    _init_metrics_provider()
    kanban_claim_counter.add(1)


def increment_kanban_complete_counter():
    """Kanban 任务完成计数"""
    _init_metrics_provider()
    kanban_complete_counter.add(1)


def increment_kanban_fail_counter():
    """Kanban 任务失败计数"""
    _init_metrics_provider()
    kanban_fail_counter.add(1)


def increment_kanban_zombie_reclaim_counter():
    """Kanban 僵尸任务回收计数"""
    _init_metrics_provider()
    kanban_zombie_reclaim_counter.add(1)


def increment_memory_recall_counter():
    """记忆召回调用计数"""
    _init_metrics_provider()
    memory_recall_counter.add(1)


def increment_memory_store_counter():
    """记忆存储调用计数"""
    _init_metrics_provider()
    memory_store_counter.add(1)


def increment_memory_recall_error_counter():
    """记忆召回错误计数"""
    _init_metrics_provider()
    memory_recall_error_counter.add(1)


def increment_sandbox_execute_counter():
    """沙箱命令执行计数"""
    _init_metrics_provider()
    sandbox_execute_counter.add(1)


def increment_sandbox_execute_error_counter():
    """沙箱命令执行错误计数"""
    _init_metrics_provider()
    sandbox_execute_error_counter.add(1)


def increment_sandbox_execute_timeout_counter():
    """沙箱命令执行超时计数"""
    _init_metrics_provider()
    sandbox_execute_timeout_counter.add(1)
