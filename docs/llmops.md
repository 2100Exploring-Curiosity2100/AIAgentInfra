# LLMOps：Langfuse 追踪 · 成本控制 · 评测 · 灰度发布

## 模块定位

围绕 LLM 应用的运营闭环，v0.2.0 提供四块能力：

| 能力 | 模块 | 核心类 |
|------|------|--------|
| 链路追踪 | `agent_infra_capability.observability` | `LangfuseBackend` / `create_tracing_backend` |
| 成本控制 | `agent_infra_capability.observability` + `agent_infra_infrastructure.llm_ops` | `CostTracker` / `CostAwareSelector` |
| 评测体系 | `agent_infra_capability.eval` | `EvalRunner` + 内置评测器 |
| 灰度发布 | `agent_infra_access.rollout` | `FeatureFlagStore` / `CanaryController` |

## Langfuse 追踪配置

```python
from agent_infra_capability.observability import create_tracing_backend

backend = create_tracing_backend(
    "langfuse",
    public_key="pk-lf-xxx",         # Langfuse 项目 Public Key
    secret_key="sk-lf-xxx",         # Langfuse 项目 Secret Key
    host="https://cloud.langfuse.com",  # 自部署时改为自己的地址
)

trace_id = await backend.start_trace("agent_task", metadata={"user": "u1"})
await backend.log_event(trace_id, "llm_call", data={"model": "gpt-4o"})
await backend.end_trace(trace_id, result={"status": "ok"})
```

- 需 `pip install "agent-infra[observability]"`；未安装依赖或未提供密钥时
  自动降级为内存字典追踪。
- `LangSmithBackend` 已弃用，迁移方法见 [upgrade-guide.md](upgrade-guide.md)。

## CostTracker 成本控制

纯内存成本追踪器，内置主流模型定价表（`DEFAULT_PRICING`，价格为估算值）：

```python
from agent_infra_capability.observability import CostTracker, ModelPricing

tracker = CostTracker(
    budget_limit=10.0,                                   # 预算（USD）
    on_budget_exceeded=lambda total, limit: print(f"超预算: {total}/{limit}"),
)

# 每次模型调用后记录用量，返回本次成本
cost = tracker.record("gpt-4o", input_tokens=1200, output_tokens=300,
                      session_id="s1", agent_name="research")

tracker.get_total()               # 总成本
tracker.get_cost("s1")            # 按会话聚合
tracker.get_breakdown()           # 按模型聚合 {"gpt-4o": 0.006, ...}
```

自定义定价：构造时传入 `pricing={"my-model": ModelPricing(...)}`；
未知模型成本记 0 并输出警告日志；预算首次超限仅触发一次回调。

### CostAwareSelector 成本感知选型

`agent_infra_infrastructure.llm_ops` 按请求复杂度选择模型档位
（复杂度 >= 0.7 → PREMIUM、>= 0.3 → STANDARD、其余 ECONOMY），
预算不足时自动降档：

```python
from agent_infra_infrastructure.llm_ops import CostAwareSelector, ModelTier, TierModel

selector = CostAwareSelector(
    models=[
        TierModel(model_name="gpt-4o", tier=ModelTier.PREMIUM, cost_per_1k_tokens=0.0125),
        TierModel(model_name="gpt-4o-mini", tier=ModelTier.ECONOMY, cost_per_1k_tokens=0.00075),
    ],
    budget_remaining_fn=lambda: 10.0 - tracker.get_total(),  # 剩余预算查询
    budget_threshold=1.0,                                    # 低于该值自动降一档
)
model = selector.select(complexity=0.8)
```

`LLMRouter` 配置 `routing_strategy="cost_aware"` 并注入 `cost_selector`
即启用该策略。另有 `PromptRegistry`（提示词版本管理）与
`ExperimentTracker`（A/B 实验稳定分桶）配套使用。

## Eval 评测体系

```python
from agent_infra_capability.eval import (
    EvalCase,
    EvalDataset,
    EvalRunner,
    ExactMatchEvaluator,
)

dataset = EvalDataset(
    cases=[
        EvalCase(input="1+1等于几？", expected="2"),
        EvalCase(input="中国首都？", expected="北京"),
    ],
    name="basic_qa",
)
# 也支持 EvalDataset.from_json / from_jsonl / from_list 加载

runner = EvalRunner(
    evaluator=ExactMatchEvaluator(case_sensitive=False),
    max_concurrency=5,
    tracing_backend=backend,   # 可选：分数推送到 Langfuse
    cost_tracker=tracker,      # 可选：报告中统计评测消耗成本
)
report = await runner.run(dataset, task_fn=my_agent_answer)  # task_fn: 输入 -> 输出
print(report.pass_rate, report.avg_score, report.p95_latency_ms, report.total_cost)
```

内置评测器：`ExactMatchEvaluator`（精确匹配）、`KeywordEvaluator`（关键词命中率）、
`LatencyEvaluator`（延迟阈值）、`CostEvaluator`（联动 CostTracker 的预算约束）、
`LLMJudgeEvaluator`（LLM 裁判，注入打分回调，未配置时返回 skipped）。

## FeatureFlag / Canary 灰度发布

`agent_infra_access.rollout` 提供应用层灰度能力（基础设施层灰度见
`k8s/ingress.yaml` 的 nginx canary 注解）：

```python
from agent_infra_access.rollout import (
    CanaryConfig,
    CanaryController,
    FeatureFlag,
    FeatureFlagStore,
)

# 特性开关：白名单直通 + 一致性哈希百分比放量
flags = FeatureFlagStore()
flags.set_flag(FeatureFlag(
    name="new_memory_system",
    enabled=True,
    rollout_percentage=20.0,          # 20% 用户命中
    user_allowlist=["vip_user_01"],   # 白名单用户直接命中
))
if flags.is_enabled("new_memory_system", user_id="u123"):
    ...  # 走新链路

# 金丝雀控制器：分流 + 指标评估 + 自动回滚
canary = CanaryController(CanaryConfig(
    name="v0.2-rollout",
    canary_percentage=10.0,    # 10% 流量进金丝雀
    max_error_rate=0.05,       # 错误率阈值
    max_latency_ms=5000.0,     # P95 延迟阈值
    min_samples=20,            # 达到样本量才触发自动评估
))
canary.start()
variant = canary.route(user_id="u123")            # "stable" / "canary"
canary.record_result(variant, success=True, latency_ms=120.0)
status = canary.evaluate()   # 超阈值自动 ROLLED_BACK，健康保持 RUNNING
canary.promote()             # 人工确认后全量（RUNNING -> PROMOTED）
```

分流均采用 md5 一致性哈希分桶，同一用户在同一开关/发布下结果稳定。
