import pytest

from agent_infra_infrastructure.graph_db import (
    GraphEdge,
    GraphNode,
    InMemoryGraphStore,
    NebulaGraphStore,
    Neo4jGraphStore,
    create_graph_store,
    nebula_store,
    neo4j_store,
)
from agent_infra_infrastructure.graph_db.nebula_store import _format_value, _safe_identifier
from agent_infra_infrastructure.models import GraphDBConfig


@pytest.fixture
def store() -> InMemoryGraphStore:
    return InMemoryGraphStore()


class TestInMemoryGraphStoreCRUD:
    """内存图存储节点/边 CRUD 测试"""

    async def test_create_and_get_node(self, store: InMemoryGraphStore) -> None:
        node = GraphNode(id="n1", label="Person", properties={"name": "张三"})
        node_id = await store.create_node(node)
        assert node_id == "n1"

        fetched = await store.get_node("n1")
        assert fetched is not None
        assert fetched.label == "Person"
        assert fetched.properties["name"] == "张三"

    async def test_get_missing_node_returns_none(self, store: InMemoryGraphStore) -> None:
        assert await store.get_node("missing") is None

    async def test_create_node_overwrites(self, store: InMemoryGraphStore) -> None:
        await store.create_node(GraphNode(id="n1", label="Person"))
        await store.create_node(GraphNode(id="n1", label="Employee", properties={"age": 30}))

        fetched = await store.get_node("n1")
        assert fetched is not None
        assert fetched.label == "Employee"
        assert fetched.properties == {"age": 30}

    async def test_create_edge(self, store: InMemoryGraphStore) -> None:
        await store.create_node(GraphNode(id="a", label="Person"))
        await store.create_node(GraphNode(id="b", label="Person"))
        edge_id = await store.create_edge(GraphEdge(source="a", target="b", type="KNOWS"))
        assert edge_id == "a-KNOWS->b"

        neighbors = await store.find_neighbors("a")
        assert [n.id for n in neighbors] == ["b"]

    async def test_delete_node(self, store: InMemoryGraphStore) -> None:
        await store.create_node(GraphNode(id="a", label="Person"))
        await store.create_node(GraphNode(id="b", label="Person"))
        await store.create_edge(GraphEdge(source="a", target="b", type="KNOWS"))

        assert await store.delete_node("b") is True
        assert await store.get_node("b") is None
        # 关联边也应被清理
        assert await store.find_neighbors("a") == []

    async def test_delete_missing_node_returns_false(self, store: InMemoryGraphStore) -> None:
        assert await store.delete_node("missing") is False

    async def test_query_returns_empty(self, store: InMemoryGraphStore) -> None:
        result = await store.query("MATCH (n) RETURN n", {"x": 1})
        assert result == []

    async def test_connect_and_close_noop(self, store: InMemoryGraphStore) -> None:
        await store.connect()
        await store.close()


class TestFindNeighborsBFS:
    """find_neighbors 多深度 BFS 与 edge_type 过滤测试"""

    @pytest.fixture
    async def chain_store(self) -> InMemoryGraphStore:
        # a -KNOWS-> b -KNOWS-> c -WORKS_AT-> d
        store = InMemoryGraphStore()
        for node_id in ("a", "b", "c", "d"):
            await store.create_node(GraphNode(id=node_id, label="Node"))
        await store.create_edge(GraphEdge(source="a", target="b", type="KNOWS"))
        await store.create_edge(GraphEdge(source="b", target="c", type="KNOWS"))
        await store.create_edge(GraphEdge(source="c", target="d", type="WORKS_AT"))
        return store

    async def test_depth_one(self, chain_store: InMemoryGraphStore) -> None:
        neighbors = await chain_store.find_neighbors("a", depth=1)
        assert [n.id for n in neighbors] == ["b"]

    async def test_depth_two(self, chain_store: InMemoryGraphStore) -> None:
        neighbors = await chain_store.find_neighbors("a", depth=2)
        assert {n.id for n in neighbors} == {"b", "c"}

    async def test_depth_three(self, chain_store: InMemoryGraphStore) -> None:
        neighbors = await chain_store.find_neighbors("a", depth=3)
        assert {n.id for n in neighbors} == {"b", "c", "d"}

    async def test_edge_type_filter(self, chain_store: InMemoryGraphStore) -> None:
        neighbors = await chain_store.find_neighbors("c", depth=1, edge_type="KNOWS")
        assert neighbors == []

        neighbors = await chain_store.find_neighbors("c", depth=1, edge_type="WORKS_AT")
        assert [n.id for n in neighbors] == ["d"]

    async def test_cycle_does_not_loop(self, store: InMemoryGraphStore) -> None:
        await store.create_node(GraphNode(id="x", label="Node"))
        await store.create_node(GraphNode(id="y", label="Node"))
        await store.create_edge(GraphEdge(source="x", target="y", type="LINK"))
        await store.create_edge(GraphEdge(source="y", target="x", type="LINK"))

        neighbors = await store.find_neighbors("x", depth=5)
        assert [n.id for n in neighbors] == ["y"]

    async def test_missing_start_node(self, store: InMemoryGraphStore) -> None:
        assert await store.find_neighbors("missing", depth=2) == []


class TestUpsertSubgraph:
    """upsert_subgraph 批量写入测试"""

    async def test_upsert_subgraph(self, store: InMemoryGraphStore) -> None:
        nodes = [
            GraphNode(id="a", label="Person"),
            GraphNode(id="b", label="Person"),
            GraphNode(id="c", label="Company"),
        ]
        edges = [
            GraphEdge(source="a", target="b", type="KNOWS"),
            GraphEdge(source="a", target="c", type="WORKS_AT"),
        ]
        await store.upsert_subgraph(nodes, edges)

        assert await store.get_node("a") is not None
        assert await store.get_node("c") is not None
        neighbors = await store.find_neighbors("a", depth=1)
        assert {n.id for n in neighbors} == {"b", "c"}

    async def test_upsert_subgraph_dedupes_edges(self, store: InMemoryGraphStore) -> None:
        nodes = [GraphNode(id="a", label="Person"), GraphNode(id="b", label="Person")]
        edges = [GraphEdge(source="a", target="b", type="KNOWS", properties={"since": 2020})]
        await store.upsert_subgraph(nodes, edges)
        # 重复 upsert 同一条边应更新属性而非重复添加
        edges2 = [GraphEdge(source="a", target="b", type="KNOWS", properties={"since": 2026})]
        await store.upsert_subgraph(nodes, edges2)

        adjacency = store._adjacency["a"]
        assert len(adjacency) == 1
        assert adjacency[0].properties["since"] == 2026


class TestFactory:
    """create_graph_store 工厂函数测试"""

    def test_memory_backend(self) -> None:
        config = GraphDBConfig(backend="memory")
        store = create_graph_store(config)
        assert isinstance(store, InMemoryGraphStore)

    def test_unknown_backend_raises(self) -> None:
        config = GraphDBConfig.model_construct(backend="unknown")
        with pytest.raises(ValueError):
            create_graph_store(config)


class TestGraphDBConfig:
    """GraphDBConfig 默认值校验"""

    def test_defaults(self) -> None:
        config = GraphDBConfig()
        assert config.backend == "memory"
        assert config.connection_url is None
        assert config.username is None
        assert config.password is None
        assert config.database == "default"
        assert config.pool_size == 10
        assert config.metadata == {}


class TestOptionalDrivers:
    """neo4j / nebula 驱动缺失时构造抛 RuntimeError"""

    def test_neo4j_missing_driver(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(neo4j_store, "AsyncGraphDatabase", None)
        with pytest.raises(RuntimeError, match="neo4j"):
            Neo4jGraphStore(GraphDBConfig(backend="neo4j"))

    def test_nebula_missing_driver(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(nebula_store, "SessionPool", None)
        with pytest.raises(RuntimeError, match="nebula3"):
            NebulaGraphStore(GraphDBConfig(backend="nebula"))


class FakeValueWrapper:
    """模拟 nebula3 ValueWrapper，cast() 返回原始 Python 值"""

    def __init__(self, value: object) -> None:
        self._value = value

    def cast(self) -> object:
        return self._value


class FakeVertex:
    """模拟 nebula3 Node（顶点），提供 tags() 与 properties(tag)"""

    def __init__(self, tags: list[str], properties: dict[str, object]) -> None:
        self._tags = tags
        self._properties = properties

    def tags(self) -> list[str]:
        return self._tags

    def properties(self, tag: str) -> dict[str, FakeValueWrapper]:
        return {k: FakeValueWrapper(v) for k, v in self._properties.items()}


class FakeResultSet:
    """模拟 nebula3 ResultSet，keys/row_size/row_values 与真实 SDK 对齐"""

    def __init__(
        self,
        columns: list[str] | None = None,
        rows: list[list[object]] | None = None,
        succeeded: bool = True,
        error: str = "",
    ) -> None:
        self._columns = columns or []
        self._rows = rows or []
        self._succeeded = succeeded
        self._error = error

    def is_succeeded(self) -> bool:
        return self._succeeded

    def error_msg(self) -> str:
        return self._error

    def keys(self) -> list[str]:
        return self._columns

    def row_size(self) -> int:
        return len(self._rows)

    def row_values(self, index: int) -> list[FakeValueWrapper]:
        return [FakeValueWrapper(v) for v in self._rows[index]]


class FakeSessionPool:
    """模拟 nebula3 SessionPool，记录构造参数与执行过的 nGQL 语句"""

    instances: list["FakeSessionPool"] = []

    def __init__(
        self, username: str, password: str, space: str, addresses: list[tuple[str, int]]
    ) -> None:
        self.username = username
        self.password = password
        self.space = space
        self.addresses = addresses
        self.init_config: object = None
        self.statements: list[str] = []
        self.results: list[FakeResultSet] = []
        self.closed = False
        FakeSessionPool.instances.append(self)

    def init(self, pool_config: object) -> bool:
        self.init_config = pool_config
        return True

    def execute(self, statement: str) -> FakeResultSet:
        self.statements.append(statement)
        return self.results.pop(0) if self.results else FakeResultSet()

    def close(self) -> None:
        self.closed = True


class FakeSessionPoolConfig:
    """模拟 nebula3 SessionPoolConfig"""

    def __init__(self) -> None:
        self.max_size = 0


@pytest.fixture
def nebula(monkeypatch: pytest.MonkeyPatch) -> NebulaGraphStore:
    """构造基于 Fake SDK 的 NebulaGraphStore，不依赖真实 nebula3 / NebulaGraph 服务"""
    FakeSessionPool.instances = []
    monkeypatch.setattr(nebula_store, "SessionPool", FakeSessionPool)
    monkeypatch.setattr(nebula_store, "SessionPoolConfig", FakeSessionPoolConfig)
    config = GraphDBConfig(
        backend="nebula",
        connection_url="10.0.0.1:9669",
        username="root",
        password="nebula",
        database="test_space",
        pool_size=5,
    )
    return NebulaGraphStore(config)


def _pool(store: NebulaGraphStore) -> FakeSessionPool:
    pool = store._pool
    assert isinstance(pool, FakeSessionPool)
    return pool


class TestNebulaConnection:
    """NebulaGraph 连接建立、space 选择与资源释放测试"""

    async def test_connect_builds_session_pool(self, nebula: NebulaGraphStore) -> None:
        await nebula.connect()
        pool = _pool(nebula)
        assert pool.username == "root"
        assert pool.password == "nebula"
        assert pool.space == "test_space"
        assert pool.addresses == [("10.0.0.1", 9669)]
        assert isinstance(pool.init_config, FakeSessionPoolConfig)
        assert pool.init_config.max_size == 5

    async def test_connect_default_address(self, monkeypatch: pytest.MonkeyPatch) -> None:
        FakeSessionPool.instances = []
        monkeypatch.setattr(nebula_store, "SessionPool", FakeSessionPool)
        monkeypatch.setattr(nebula_store, "SessionPoolConfig", FakeSessionPoolConfig)
        store = NebulaGraphStore(GraphDBConfig(backend="nebula"))
        await store.connect()
        assert _pool(store).addresses == [("127.0.0.1", 9669)]
        assert _pool(store).username == "root"

    async def test_lazy_connect_on_execute(self, nebula: NebulaGraphStore) -> None:
        # 未显式 connect 时，首次执行自动建立连接
        await nebula.query("SHOW HOSTS")
        assert _pool(nebula).statements == ["SHOW HOSTS"]

    async def test_close_releases_pool(self, nebula: NebulaGraphStore) -> None:
        await nebula.connect()
        pool = _pool(nebula)
        await nebula.close()
        assert pool.closed is True
        assert nebula._pool is None
        # 重复 close 不报错
        await nebula.close()


class TestNebulaCRUD:
    """NebulaGraph 节点/边 CRUD 的 nGQL 语句正确性测试"""

    async def test_create_node_statement(self, nebula: NebulaGraphStore) -> None:
        node = GraphNode(id="n1", label="Person", properties={"name": "张三", "age": 30})
        assert await nebula.create_node(node) == "n1"
        assert _pool(nebula).statements == [
            'INSERT VERTEX `Person`(`name`, `age`) VALUES "n1":("张三", 30)'
        ]

    async def test_create_edge_statement(self, nebula: NebulaGraphStore) -> None:
        edge = GraphEdge(source="a", target="b", type="KNOWS", properties={"since": 2020})
        assert await nebula.create_edge(edge) == "a-KNOWS->b"
        assert _pool(nebula).statements == [
            'INSERT EDGE `KNOWS`(`since`) VALUES "a"->"b":(2020)'
        ]

    async def test_create_node_rejects_illegal_label(self, nebula: NebulaGraphStore) -> None:
        node = GraphNode(id="n1", label="Bad`Label", properties={})
        with pytest.raises(ValueError, match="非法"):
            await nebula.create_node(node)

    async def test_get_node_found(self, nebula: NebulaGraphStore) -> None:
        await nebula.connect()
        vertex = FakeVertex(tags=["Person"], properties={"name": "张三"})
        _pool(nebula).results = [FakeResultSet(columns=["v"], rows=[[vertex]])]
        node = await nebula.get_node("n1")
        assert node is not None
        assert node.id == "n1"
        assert node.label == "Person"
        assert node.properties == {"name": "张三"}
        assert _pool(nebula).statements == ['FETCH PROP ON * "n1" YIELD vertex AS v']

    async def test_get_node_missing_returns_none(self, nebula: NebulaGraphStore) -> None:
        await nebula.connect()
        _pool(nebula).results = [FakeResultSet(columns=["v"], rows=[])]
        assert await nebula.get_node("missing") is None

    async def test_delete_node_statement(self, nebula: NebulaGraphStore) -> None:
        assert await nebula.delete_node("n1") is True
        assert _pool(nebula).statements == ['DELETE VERTEX "n1" WITH EDGE']


class TestNebulaQuery:
    """nGQL 查询执行、参数替换与结果解析测试"""

    async def test_query_parses_result(self, nebula: NebulaGraphStore) -> None:
        await nebula.connect()
        _pool(nebula).results = [
            FakeResultSet(columns=["name", "age"], rows=[["张三", 30], ["李四", 25]])
        ]
        records = await nebula.query("MATCH (v:Person) RETURN v.name AS name, v.age AS age")
        assert records == [{"name": "张三", "age": 30}, {"name": "李四", "age": 25}]

    async def test_query_substitutes_params(self, nebula: NebulaGraphStore) -> None:
        await nebula.query("FETCH PROP ON Person $id YIELD vertex AS v", {"id": "n1"})
        assert _pool(nebula).statements == ['FETCH PROP ON Person "n1" YIELD vertex AS v']

    async def test_execute_failure_raises(self, nebula: NebulaGraphStore) -> None:
        await nebula.connect()
        _pool(nebula).results = [FakeResultSet(succeeded=False, error="SpaceNotFound")]
        with pytest.raises(RuntimeError, match="SpaceNotFound"):
            await nebula.query("SHOW TAGS")

    async def test_find_neighbors_statement_and_parse(self, nebula: NebulaGraphStore) -> None:
        await nebula.connect()
        _pool(nebula).results = [
            FakeResultSet(
                columns=["id", "labels", "props"],
                rows=[["b", ["Person"], {"name": "李四"}]],
            )
        ]
        neighbors = await nebula.find_neighbors("a", depth=2, edge_type="KNOWS")
        assert _pool(nebula).statements == [
            'GO 1 TO 2 STEPS FROM "a" OVER `KNOWS` '
            "YIELD DISTINCT id($$) AS id, tags($$) AS labels, properties($$) AS props"
        ]
        assert len(neighbors) == 1
        assert neighbors[0].id == "b"
        assert neighbors[0].label == "Person"
        assert neighbors[0].properties == {"name": "李四"}

    async def test_find_neighbors_depth_zero(self, nebula: NebulaGraphStore) -> None:
        assert await nebula.find_neighbors("a", depth=0) == []

    async def test_upsert_subgraph_issues_all_statements(self, nebula: NebulaGraphStore) -> None:
        nodes = [GraphNode(id="a", label="Person"), GraphNode(id="b", label="Person")]
        edges = [GraphEdge(source="a", target="b", type="KNOWS")]
        await nebula.upsert_subgraph(nodes, edges)
        statements = _pool(nebula).statements
        assert len(statements) == 3
        assert statements[0].startswith("INSERT VERTEX `Person`")
        assert statements[2].startswith("INSERT EDGE `KNOWS`")


class TestNebulaHelpers:
    """nGQL 辅助函数测试"""

    def test_format_value_scalars(self) -> None:
        assert _format_value(True) == "true"
        assert _format_value(False) == "false"
        assert _format_value(42) == "42"
        assert _format_value(3.14) == "3.14"
        assert _format_value("plain") == '"plain"'

    def test_format_value_escapes_string(self) -> None:
        assert _format_value('say "hi"') == '"say \\"hi\\""'
        assert _format_value("a\\b") == '"a\\\\b"'

    def test_format_value_complex_serialized(self) -> None:
        assert _format_value({"k": 1}) == '"{\\"k\\": 1}"'

    def test_safe_identifier(self) -> None:
        assert _safe_identifier("Person") == "Person"
        with pytest.raises(ValueError):
            _safe_identifier("bad`name")
        with pytest.raises(ValueError):
            _safe_identifier("")


class TestNebulaFactory:
    """工厂创建 nebula 后端测试"""

    def test_nebula_backend(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(nebula_store, "SessionPool", FakeSessionPool)
        monkeypatch.setattr(nebula_store, "SessionPoolConfig", FakeSessionPoolConfig)
        config = GraphDBConfig(backend="nebula", database="space1")
        store = create_graph_store(config)
        assert isinstance(store, NebulaGraphStore)
        assert store.config.database == "space1"
