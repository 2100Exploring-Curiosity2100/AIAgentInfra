# 多 Agent 编排引擎（multi_agent）

## 模块定位

`agent_infra_orchestration.multi_agent` 提供多 Agent 协作的完整基座：统一通信协议、
策略化任务分发、字段级版本号的共享状态协调与冲突消解，最上层由
`MultiAgentOrchestrator` 门面串联为一站式协作入口：

```
                    ┌────────────────────────┐
  run_collaboration │ MultiAgentOrchestrator │
          ─────────►│     （协作门面）         │
                    └───────────┬────────────┘
        TaskDispatcher          │        ConflictResolver
   （策略分发/幂等/DAG 并行）     │   （LastWriteWins/Priority/Voting）
                    ┌───────────┴────────────┐
                    │    StateCoordinator    │
                    │ （字段级版本号/冲突检测）  │
                    └────────────────────────┘
        底层契约：AgentMessage / AgentEnvelope（7 种 MessageType）
```

## 通信协议（protocol）

Agent 间协作的唯一消息契约：

- **`MessageType`**：7 种消息类型——`TASK_ASSIGN`（任务指派）、`TASK_RESULT`（任务结果）、
  `STATE_SYNC`（状态同步）、`CONFLICT_RESOLVE`（冲突消解）、`HEARTBEAT`（心跳）、
  `ACK` / `NACK`（确认/否认）
- **`AgentMessage`**：携带 `sender_id` / `receiver_ids` / `payload` / `correlation_id` /
  `trace_id` / `priority` / `ttl_seconds`，`is_expired()` 判断消息是否超过 TTL
- **`AgentEnvelope`**：包裹 `AgentMessage` 并附加 `idempotency_key` 幂等键，
  `dedup_key` 由 `correlation_id`（缺省回退 `message_id`）与幂等键组合而成，用于去重

## 任务分发（TaskDispatcher）

`TaskDispatcher` 负责把任务派给合适的 Agent，核心能力：

1. **三种分发策略**（ABC + 工厂 `create_dispatch_strategy(name)`）：

   | 策略 | 名称 | 选择逻辑 |
   |------|------|----------|
   | `RoundRobinStrategy` | `round_robin` | 按顺序循环选择（默认） |
   | `PriorityStrategy` | `priority` | 选择优先级最高的 Agent |
   | `CapabilityMatchStrategy` | `capability_match` | 能力标签完全覆盖任务需求，能力集合最小者优先（避免占用全能 Agent） |

2. **幂等去重**：`dispatch(envelope, agents)` 对重复 `dedup_key` 的消息直接返回
   `NACK`，不重复执行；正常执行后返回 `TASK_RESULT` 消息
3. **DAG 并行分发**：`dispatch_dag(tasks, agents)` 复用 TaskPlanner 的拓扑排序，
   同层无依赖任务通过 `asyncio.gather` 并行执行

参与协作的 Agent 继承 `CollaborativeAgent`，声明 `capabilities`（能力标签）与
`priority`，实现 `execute(task)`；可覆写 `state_updates()` 返回本轮待合并的共享状态写入。

## 状态协调（StateCoordinator）

字段级版本号（逻辑时钟）的共享状态管理：

- `write_field(field, value, writer_id)`：写入字段并递增该字段版本号
- `merge_states(agent_states)`：合并多个 Agent 的状态写入——同字段仅一个写入方
  （或多方写入相同值）时直接应用；多方并发写入不同值时**不应用**，产出
  `StateConflict` 冲突记录交由冲突消解器处理
- `snapshot()`：返回当前状态快照（字段 → 值）

## 冲突消解（ConflictResolver）

三种内置消解策略（均可选注入 `TracingBackend` 上报消解事件）：

| 消解器 | 策略 | 说明 |
|--------|------|------|
| `LastWriteWinsResolver` | `last_write_wins` | 采纳最后一个写入方的值（默认） |
| `PriorityResolver` | `priority` | 按 Agent 优先级映射选胜者，未配置视为 0 |
| `VotingResolver` | `voting` | 多数票胜出；平票时调用可选 `escalate` 回调，未配置则回退 LastWriteWins |

## run_collaboration 完整示例

```python
from agent_infra_orchestration.coordinator.planner import SubTask
from agent_infra_orchestration.multi_agent import (
    CapabilityMatchStrategy,
    CollaborativeAgent,
    DispatchTask,
    MultiAgentOrchestrator,
    PriorityResolver,
    TaskDispatcher,
)


class RiskAgent(CollaborativeAgent):
    """风控 Agent：审核任务并写入共享状态"""

    def __init__(self):
        super().__init__(agent_id="risk_agent", capabilities=["risk"])

    async def execute(self, task: SubTask):
        return "风控审核通过"

    def state_updates(self):
        return {"risk_status": "approved"}


class PaymentAgent(CollaborativeAgent):
    """支付 Agent：执行付款"""

    def __init__(self):
        super().__init__(agent_id="pay_agent", capabilities=["payment"])

    async def execute(self, task: SubTask):
        return "付款成功"


orchestrator = MultiAgentOrchestrator(
    dispatcher=TaskDispatcher(strategy=CapabilityMatchStrategy()),
    resolver=PriorityResolver(priorities={"risk_agent": 10, "pay_agent": 1}),
)

result = await orchestrator.run_collaboration(
    tasks=[
        DispatchTask(id="risk_review", description="风控审核",
                     required_capabilities=["risk"]),
        # dependencies 声明 DAG 依赖：付款在风控完成后执行
        DispatchTask(id="do_payment", description="执行付款",
                     required_capabilities=["payment"], dependencies=["risk_review"]),
    ],
    agents=[RiskAgent(), PaymentAgent()],
)

print(result.status)                    # TaskStatus.COMPLETED
print(result.task_results)              # {"risk_review": "风控审核通过", "do_payment": "付款成功"}
print(result.final_state)               # {"risk_status": "approved"}
print(result.conflicts)                 # 检测到的并发写入冲突列表
print(result.resolutions)               # 冲突消解结果列表
```

`run_collaboration` 内部流程：DAG 分发（同层并行）→ 收集各 Agent 的
`state_updates()` → `merge_states` 检测冲突 → 逐条冲突消解并回写 →
汇总为 `CollaborationResult`（任务结果/状态、冲突与消解记录、最终状态快照）。

## 设计要点

- **全内存、全 async**：不依赖外部消息队列，可直接嵌入编排层工作流
- **幂等安全**：信封级 `dedup_key` 去重，重复投递不会重复执行任务
- **可观测**：structlog 中文日志全程记录分发/合并/消解过程；冲突消解可选
  推送 `TracingBackend`
- **金融端到端用例**：结合确定性兜底与安全围栏的完整链路示例见
  [safety-and-compliance.md](safety-and-compliance.md) 与
  `tests/e2e/test_e2e_integration.py::test_v03_financial_safety_pipeline_end_to_end`
