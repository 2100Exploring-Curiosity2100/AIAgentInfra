# 技能编排与演化（skills）

## 模块定位

`agent_infra_capability.skills` 提供技能全生命周期管理：注册（本地/Nacos 后端
同步）、链式/DAG 编排执行、以及从执行经验中自动沉淀候选技能的演化引擎。

## 核心类

### SkillRegistry + 注册后端

技能注册中心，可选挂接后端做跨实例同步：

```python
from agent_infra_capability.models import SkillDefinition
from agent_infra_capability.skills import SkillRegistry, create_skill_backend

# 后端可选：local（文件目录）/ nacos（需安装 agent-infra[skills]）
backend = create_skill_backend("local", base_dir="./skills_repo")
registry = SkillRegistry(backend=backend)

registry.register(SkillDefinition(
    name="analyze",
    version="1.0.0",
    description="需求分析技能",
    tags=["nlp"],
))
```

### SkillOrchestrator：链式与 DAG 编排

编排器通过注入的**执行回调**运行技能，不与具体执行引擎耦合：

```python
from typing import Any

from agent_infra_capability.models import SkillDefinition
from agent_infra_capability.skills import (
    SkillChain,
    SkillDAG,
    SkillOrchestrator,
    SkillStep,
)

async def executor(skill: SkillDefinition, context: dict[str, Any]) -> Any:
    """技能执行回调：按技能定义执行并返回输出"""
    return f"{skill.name} 完成"

orchestrator = SkillOrchestrator(registry, executor)

# 链式编排：顺序执行，前序失败默认中止（skip_on_failure 可跳过）
chain = (
    SkillChain()
    .add(SkillStep(skill_name="analyze"))
    .add(SkillStep(skill_name="generate", retry=2))          # 失败重试 2 次
    .add(SkillStep(skill_name="report", skip_on_failure=True))
)
results = await orchestrator.run_chain(chain, context={"query": "用户问题"})
# 每步输出写入 context["results"][skill_name]，供下游步骤读取

# DAG 编排：按依赖拓扑分层，同层并行执行；有环抛 ValueError
dag = (
    SkillDAG()
    .add(SkillStep(skill_name="fetch_a"))
    .add(SkillStep(skill_name="fetch_b"))
    .add(SkillStep(skill_name="merge", depends_on=["fetch_a", "fetch_b"]))
)
results = await orchestrator.run_dag(dag, context={})
```

执行结果为 `SkillExecutionResult` 列表，含 `skill_name` / `success` / `output` /
`error` / `duration_ms` / `attempts`。上游失败时下游节点自动标记失败并跳过。

### SkillEvolutionEngine：技能演化

从任务执行经验中提炼候选技能，重复出现且成功率达标后可晋升为正式技能：

```python
from agent_infra_capability.skills import ExperienceRecord, SkillEvolutionEngine

engine = SkillEvolutionEngine(
    registry,
    min_success_count=2,      # 成功次数达标才可晋升
    min_quality_score=0.6,    # 质量分（成功率）阈值
)

# 每次会话结束后提交经验（工具调用轨迹）；失败会话/无工具调用返回 None
engine.extract_experience(ExperienceRecord(
    session_id="sess_001",
    success=True,
    tool_calls=[{"tool": "query_db"}, {"tool": "render_chart"}],
    metadata={"skill_name": "data_report", "description": "数据报表生成"},
))

candidates = engine.list_candidates()          # 查看候选技能
skill = engine.promote("data_report")          # 达标后晋升注册为 SkillDefinition
```

候选技能名优先取 `metadata["skill_name"]`，未提供时按工具调用序列拼接；
同名候选自动合并并重算成功率。

## 配置说明

| 项 | 说明 |
|----|------|
| `create_skill_backend("local", base_dir=...)` | 技能以 JSON 文件落盘到指定目录 |
| `create_skill_backend("nacos", server_addresses=..., namespace=..., group=...)` | 通过 Nacos 配置中心同步，需 `pip install "agent-infra[skills]"` |
| `SkillStep.retry` | 单步失败重试次数，默认 0 |
| `SkillStep.skip_on_failure` | 失败时跳过而非中止整条链，默认 False |

后端同步为尽力而为：Nacos 不可用时仅记录警告日志，注册中心本地功能不受影响。
