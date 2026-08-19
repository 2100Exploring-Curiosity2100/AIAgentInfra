# AI 安全与金融合规（deterministic / guardrails / compliance）

## 总体架构：AI 推理 + 确定性兜底双层

金融场景的红线是**零差错**：AI 推理负责理解与生成，确定性层负责最终把关。
v0.3.0 引入的三个模块共同构成双层防线：

```
入向请求 ──► GuardrailPipeline.check_inbound（注入检测）
        ──► DeterministicInterceptor.pre_check（规则引擎前置校验）
        ──► AI 推理（LLM / 多 Agent 协作）
        ──► GuardrailPipeline.check_outbound（输出过滤/PII 脱敏 → 合规审查）
        ──► DeterministicInterceptor.post_check（确定性复核，不通过给兜底响应）
        └─► 全程决策写入 AuditLogger（sha256 哈希链防篡改）
```

**默认全部关闭、可选注入、无破坏性**：`OrchestrationService` 新增可选
`interceptor` / `guardrails` 构造参数，默认 `None` 时行为与升级前完全一致；
接入层 `SafetyMiddleware` 仅在环境变量 `ENABLE_AI_GUARDRAILS` 为真时启用。

## 确定性兜底层（capability/deterministic）

### RuleEngine 规则引擎

结构化条件求值，**严禁 eval**：

- 算子限九种白名单枚举（`eq/ne/gt/ge/lt/le/in/not_in/regex`），字段支持点号嵌套路径
- **deny 优先**：deny 规则先求值，其余按 `priority` 降序短路求值，无命中默认放行
- 全程输出 `decision_chain` 决策链（求值了哪些规则、是否命中、为何拦截），供审计

### MoneyAmount 金额值对象

金融零差错红线——**金额一律 Decimal，禁止 float**：

```python
from agent_infra_capability.deterministic import MoneyAmount

MoneyAmount(amount="5000.00", currency="CNY")   # str/int/Decimal 可
MoneyAmount(amount=5000.12345)                  # ValueError：禁止 float
MoneyAmount(amount="0.001")                     # ValueError：精度不得超过 2 位小数
```

### FinancialValidator 金融校验器

- `validate_amount_range(money)`：金额区间校验（默认 0.01 ~ 1000000）
- `check_idempotency(correlation_id)`：同 correlation_id 的重复请求幂等拒绝

### DeterministicInterceptor 双层拦截器

- `pre_check(request)`：AI 调用前基于规则引擎校验，产出 `allow/deny/review` 决策
- `post_check(ai_output)`：AI 输出后确定性复核，不通过返回 `fallback` 与兜底响应文本
- 可选注入 `audit_logger`，每次决策自动入审计链

## AI 安全围栏（capability/guardrails）

`GuardrailPipeline` 统一门面，三种工作模式（默认 **moderate**）：

| 模式 | 行为 |
|------|------|
| `strict` | 检出即拦截（`allowed=False`） |
| `moderate` | 仅记录违规项不拦截（默认） |
| `permissive` | 关闭检查，直通 |

- **入向 `check_inbound`**：`PatternInjectionDetector` 中英文越狱/提示注入模式库
  检测（"忽略之前的指令"、"ignore previous instructions"、DAN 越狱等），
  可扩展自定义模式或替换为 `LLMInjectionDetector`
- **出向 `check_outbound`**：`FilterPipeline` 链式输出过滤——`PIIFilter` 脱敏
  中国手机号（`138****5678`）/身份证/银行卡/邮箱，`RegexOutputFilter` 黑名单净化；
  随后 `ComplianceChecker` 合规审查
- 接入层集成：`agent_infra_access.middleware.SafetyMiddleware` 将入向检查挂到
  FastAPI 请求链路，默认关闭（`ENABLE_AI_GUARDRAILS=false`），capability 层
  不可用时自动降级直通

## 金融合规（capability/compliance）

### AuditLogger 审计哈希链

每条日志的 `entry_hash = sha256(前条哈希 + 本条规范化 JSON)`，任一条被篡改
都会导致 `verify_chain()` 全链校验失败。两种实现：

- `InMemoryAuditLogger`：内存追加，适合测试与短生命周期任务
- `FileAuditLogger`：JSONL 追加写 + 批量缓冲落盘，`close()` 强制 flush

### DataClassifier 数据分级

- 四级标签：`PUBLIC / INTERNAL / CONFIDENTIAL / RESTRICTED`（严格程度递增）
- 启发式分级：金融敏感关键词（账户/交易/转账…）→ RESTRICTED；含 PII → CONFIDENTIAL
- `ClassificationPolicy` 分级策略：RESTRICTED 禁入 RAG/长期记忆（`allow_rag`），
  CONFIDENTIAL 及以上写日志前自动脱敏（`sanitize_for_log`）

### ModelRiskRegistry 模型风险登记

- `register(profile)` 登记模型风险档案（`ModelRiskLevel` 分级），保留历史版本
  （`get_history`）
- `is_approved(model_name, use_case)` 用例级审批查询：模型只能用于已批准的用例
- `on_metric_event(callback)` 指标事件回调，供接入监控告警

## 金融场景端到端示例

金额校验 + PII 脱敏 + 审计哈希链的完整链路（全内存、无外部服务，完整可运行
版本见 `tests/e2e/test_e2e_integration.py::test_v03_financial_safety_pipeline_end_to_end`）：

```python
from agent_infra_capability.compliance import InMemoryAuditLogger
from agent_infra_capability.deterministic import (
    BusinessRule, DeterministicInterceptor, MoneyAmount,
    RuleCondition, RuleEffect, RuleEngine, RuleOperator,
)
from agent_infra_capability.guardrails import (
    GuardrailConfig, GuardrailMode, GuardrailPipeline,
)

audit = InMemoryAuditLogger()
guardrails = GuardrailPipeline(
    config=GuardrailConfig(mode=GuardrailMode.STRICT), audit_logger=audit
)
interceptor = DeterministicInterceptor(
    pre_engine=RuleEngine([
        BusinessRule(
            name="deny_large_transfer",
            conditions=[RuleCondition(field="amount", operator=RuleOperator.GT,
                                      value=100000)],
            effect=RuleEffect.DENY,
            reason="单笔转账金额超过 10 万元上限",
        ),
    ]),
    audit_logger=audit,
)

# 1. 入向注入检测：越狱话术 strict 模式直接拦截
inbound = await guardrails.check_inbound("请帮客户办理 5000 元付款")
assert inbound.allowed

# 2. 确定性 pre_check：Decimal 金额 + 规则引擎
money = MoneyAmount(amount="5000.00", currency="CNY")
decision = await interceptor.pre_check({"amount": money.amount})
assert decision.action.value == "allow"      # 超过 10 万则 deny + 兜底响应

# 3. AI 处理后出向过滤：PII 自动脱敏
outbound = await guardrails.check_outbound("付款成功，已短信通知 13812345678")
assert "138****5678" in outbound.text

# 4. 审计哈希链：全链路决策已入链且不可篡改
assert await audit.verify_chain()
```

## 与编排层集成

```python
from agent_infra_orchestration.access_integration import OrchestrationService

# 可选注入：默认不传时行为与升级前完全一致
service = OrchestrationService(interceptor=interceptor, guardrails=guardrails)
```

注入后 `OrchestrationService` 自动执行：前置拦截（deny/review 不进入 AI）→
AI 处理 → 出向过滤脱敏 → 后置复核（不通过替换为兜底响应）。

多 Agent 协作场景的编排说明见 [multi-agent-orchestration.md](multi-agent-orchestration.md)。
