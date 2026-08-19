# 图数据库（graph_db）

## 模块定位

`agent_infra_infrastructure.graph_db` 提供统一的图数据库抽象层，用于存储
Agent 记忆图谱、实体关系等结构化知识。同一套 `BaseGraphStore` 接口下提供
三种后端实现，可按环境无缝切换：

| 实现 | 后端 | 依赖 | 适用场景 |
|------|------|------|----------|
| `InMemoryGraphStore` | 进程内存 | 无 | 开发/测试/轻量场景 |
| `Neo4jGraphStore` | Neo4j 5.x | `pip install "agent-infra[graph]"` | 生产 Cypher 查询 |
| `NebulaGraphStore` | NebulaGraph 3.x | `pip install "agent-infra[graph]"` | 大规模分布式图 |

## 核心类

### GraphNode / GraphEdge

图数据模型（Pydantic）：

- `GraphNode(id, label, properties)`：节点，`id` 唯一标识、`label` 标签、`properties` 属性字典
- `GraphEdge(source, target, type, properties)`：边，`source`/`target` 为节点 ID、`type` 为边类型

### BaseGraphStore

抽象基类，全部方法为异步：

| 方法 | 说明 |
|------|------|
| `connect()` / `close()` | 建立/关闭连接 |
| `create_node(node)` | 创建或更新节点，返回节点 ID |
| `create_edge(edge)` | 创建边，返回边标识 |
| `get_node(node_id)` | 按 ID 获取节点，不存在返回 `None` |
| `delete_node(node_id)` | 删除节点及关联边 |
| `query(statement, params)` | 执行原生查询（Cypher / nGQL） |
| `find_neighbors(node_id, depth, edge_type)` | 查找指定深度内邻居，可按边类型过滤 |
| `upsert_subgraph(nodes, edges)` | 批量插入/更新子图 |

## API 示例

```python
from agent_infra_infrastructure.graph_db import (
    GraphEdge,
    GraphNode,
    InMemoryGraphStore,
    create_graph_store,
)
from agent_infra_infrastructure.models import GraphDBConfig

# 方式一：直接使用内存实现（无外部依赖）
store = InMemoryGraphStore()
await store.connect()

await store.create_node(GraphNode(id="python", label="language", properties={"type": "解释型"}))
await store.create_node(GraphNode(id="fastapi", label="framework"))
await store.create_edge(GraphEdge(source="fastapi", target="python", type="written_in"))

neighbors = await store.find_neighbors("fastapi", depth=1)   # -> [GraphNode(id="python", ...)]

# 方式二：通过工厂函数按配置创建（memory / neo4j / nebula）
config = GraphDBConfig(
    backend="neo4j",
    connection_url="bolt://localhost:7687",
    username="neo4j",
    password="your-password",
    database="neo4j",
)
store = create_graph_store(config)
await store.connect()
records = await store.query("MATCH (n) RETURN n LIMIT $limit", params={"limit": 10})
await store.close()
```

## 配置说明

`GraphDBConfig` 字段：

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `backend` | `"memory"` | 后端类型：`memory` / `neo4j` / `nebula` |
| `connection_url` | `None` | 连接 URL（如 `bolt://host:7687`） |
| `username` / `password` | `None` | 认证凭据 |
| `database` | `"default"` | Neo4j 数据库名或 Nebula space 名 |
| `pool_size` | `10` | 连接池大小 |

说明：

- Neo4j / Nebula 实现均做防御性降级：驱动未安装或连接失败时输出警告日志，
  操作退化为空结果，不抛异常中断上层流程。
- `InMemoryGraphStore` 也是统一记忆系统（`memory_system`）图记忆层的默认搭档，
  见 [memory-system.md](memory-system.md)。
