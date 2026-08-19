# 统一记忆系统（memory_system）

## 模块定位

`agent_infra_capability.memory_system` 在原三层记忆（短期/情景/语义）的基础上
新增**图谱记忆层**，并提供统一门面 `UnifiedMemorySystem`：

```
                 ┌──────────────────────┐
   store/retrieve│  UnifiedMemorySystem │ consolidate/forget
        ────────►│  （统一门面）          │◄────────
                 └──────────┬───────────┘
              MemoryRouter  │  MemoryConsolidator
        （查询分类/存储路由） │ （提升/衰减/遗忘）
        ┌──────────┬────────┴───┬────────────┐
   ShortTermMemory EpisodicMemory SemanticMemory GraphMemory
     （短期）        （情景）        （语义）    （图谱，可选）
```

## 核心类

### UnifiedMemorySystem

统一记忆门面，聚合四层记忆：

```python
from agent_infra_capability.memory_system import UnifiedMemorySystem
from agent_infra_capability.models import MemoryItem, MemoryType
from agent_infra_infrastructure.graph_db import InMemoryGraphStore

memory = UnifiedMemorySystem(
    short_term_max_items=1000,          # 短期记忆容量
    episodic_ttl=3600,                  # 情景记忆 TTL（秒）
    semantic_top_k=5,                   # 语义检索默认 top_k
    graph_store=InMemoryGraphStore(),   # 传入图存储即启用图谱记忆层
)

# 存储：路由器按 memory_type / importance / relationships 决定目标层
await memory.store(MemoryItem(
    content="FastAPI 基于 Python 构建",
    memory_type=MemoryType.GRAPH,
    relationships=[{"target": "python", "type": "written_in"}],
))

# 检索：含"关系/相关"等关键词的查询优先走图层，其余聚合各层
results = await memory.retrieve("FastAPI 相关知识", top_k=5)

# 按会话构建上下文（各层分别取回）
context = await memory.get_context("session_001")

# 记忆整合：高频访问/高重要性条目提升，衰减到阈值以下的遗忘
stats = await memory.consolidate()      # {"promote": n, "keep": n, "forget": n}

# 遗忘指定条目 / 全部清空
await memory.forget(item_id)
await memory.clear_all()
```

### MemoryRouter

规则版查询分类与存储路由：

- `classify(query) -> QueryKind`：含关系类关键词（"关系/相关/related..."）→
  `RELATIONAL`；不超过 3 个词的短查询 → `KEYWORD`；其余 → `SEMANTIC`
- `route(item) -> MemoryType`：条目已设置 `memory_type` 时直接返回；否则
  `importance >= 0.8` → 语义层，有 `relationships` → 图层，其余 → 短期层

### GraphMemory

图谱记忆层，基于任意 `BaseGraphStore` 实现：

- 默认实体抽取器把记忆条目作为 `memory` 节点、`relationships` 生成 `entity`
  节点与边，通过 `upsert_subgraph` 批量写入
- `find_related(entity_id, depth)`：委托图存储查询相关实体

### MemoryConsolidator / ConsolidationPolicy

记忆整合器，对短期层条目分桶为 `promote` / `keep` / `forget`：

| 策略字段 | 默认值 | 说明 |
|----------|--------|------|
| `promote_access_threshold` | `3` | 访问次数达到即提升 |
| `promote_importance_threshold` | `0.7` | 重要性达到即提升 |
| `decay_factor` | `0.9` | 每轮整合的重要性衰减系数 |
| `forget_threshold` | `0.1` | 衰减后低于该值则遗忘 |

## 配置说明

- `redis_url`：情景记忆的 Redis 连接（未提供时使用内存回退存储）
- `vector_store_url`：语义记忆的向量库连接（未提供时使用内存嵌入检索）
- `graph_store`：图存储实例，不传则禁用图层；`GRAPH` 类型条目自动降级到短期层
- 图存储后端选择见 [graph-db.md](graph-db.md)

与旧版 `memory.MemoryManager`（三层）完全兼容：`UnifiedMemorySystem` 是新增
门面而非替换，存量代码无需修改。
