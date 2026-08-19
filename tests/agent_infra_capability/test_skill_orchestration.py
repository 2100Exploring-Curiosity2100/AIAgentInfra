"""技能编排、经验演化与团队 Registry 后端测试"""

from pathlib import Path
from typing import Any

import pytest

from agent_infra_capability.models import SkillDefinition, SkillSource
from agent_infra_capability.skills import (
    CandidateSkill,
    ExperienceRecord,
    LocalFileBackend,
    SkillChain,
    SkillDAG,
    SkillEvolutionEngine,
    SkillOrchestrator,
    SkillRegistry,
    SkillRegistryBackend,
    SkillStep,
    create_skill_backend,
)
from agent_infra_capability.skills import backends as backends_module


def make_registry(*names: str) -> SkillRegistry:
    registry = SkillRegistry()
    for name in names:
        registry.register(SkillDefinition(name=name, description=f"技能 {name}"))
    return registry


async def echo_executor(skill: SkillDefinition, context: dict[str, Any]) -> str:
    return f"output_of_{skill.name}"


class FlakyExecutor:
    """前 N 次调用失败的执行器，用于测试重试"""

    def __init__(self, fail_times: dict[str, int]):
        self.fail_times = dict(fail_times)
        self.calls: list[str] = []

    async def __call__(self, skill: SkillDefinition, context: dict[str, Any]) -> str:
        self.calls.append(skill.name)
        remaining = self.fail_times.get(skill.name, 0)
        if remaining > 0:
            self.fail_times[skill.name] = remaining - 1
            raise RuntimeError(f"{skill.name} 执行失败")
        return f"output_of_{skill.name}"


class MemoryBackend(SkillRegistryBackend):
    """内存后端，用于测试 registry 同步"""

    def __init__(self) -> None:
        self.skills: dict[str, SkillDefinition] = {}

    def publish(self, skill: SkillDefinition) -> bool:
        self.skills[skill.name] = skill
        return True

    def remove(self, skill_name: str) -> bool:
        return self.skills.pop(skill_name, None) is not None

    def fetch_all(self) -> list[SkillDefinition]:
        return list(self.skills.values())


# ---------------------------------------------------------------------------
# SkillChain
# ---------------------------------------------------------------------------


async def test_chain_sequential_execution_and_context() -> None:
    registry = make_registry("a", "b", "c")
    orchestrator = SkillOrchestrator(registry, echo_executor)
    chain = SkillChain(
        [SkillStep(skill_name="a"), SkillStep(skill_name="b"), SkillStep(skill_name="c")]
    )
    context: dict[str, Any] = {}
    results = await orchestrator.run_chain(chain, context)

    assert [r.skill_name for r in results] == ["a", "b", "c"]
    assert all(r.success for r in results)
    assert context["results"] == {
        "a": "output_of_a",
        "b": "output_of_b",
        "c": "output_of_c",
    }


async def test_chain_abort_on_failure() -> None:
    registry = make_registry("a", "c")  # b 未注册
    orchestrator = SkillOrchestrator(registry, echo_executor)
    chain = SkillChain(
        [SkillStep(skill_name="a"), SkillStep(skill_name="b"), SkillStep(skill_name="c")]
    )
    results = await orchestrator.run_chain(chain, {})

    assert results[0].success is True
    assert results[1].success is False
    assert "未注册" in (results[1].error or "")
    assert results[2].success is False  # 链中止，未执行


async def test_chain_skip_on_failure_continues() -> None:
    registry = make_registry("a", "c")
    orchestrator = SkillOrchestrator(registry, echo_executor)
    chain = SkillChain(
        [
            SkillStep(skill_name="a"),
            SkillStep(skill_name="b", skip_on_failure=True),
            SkillStep(skill_name="c"),
        ]
    )
    results = await orchestrator.run_chain(chain, {})
    assert [r.success for r in results] == [True, False, True]


async def test_chain_retry() -> None:
    registry = make_registry("a")
    executor = FlakyExecutor({"a": 2})
    orchestrator = SkillOrchestrator(registry, executor)
    chain = SkillChain([SkillStep(skill_name="a", retry=2)])
    results = await orchestrator.run_chain(chain, {})

    assert results[0].success is True
    assert results[0].attempts == 3


async def test_chain_retry_exhausted() -> None:
    registry = make_registry("a")
    executor = FlakyExecutor({"a": 5})
    orchestrator = SkillOrchestrator(registry, executor)
    chain = SkillChain([SkillStep(skill_name="a", retry=1)])
    results = await orchestrator.run_chain(chain, {})

    assert results[0].success is False
    assert results[0].attempts == 2
    assert "执行失败" in (results[0].error or "")


# ---------------------------------------------------------------------------
# SkillDAG
# ---------------------------------------------------------------------------


def test_dag_topological_layers() -> None:
    dag = SkillDAG(
        [
            SkillStep(skill_name="d", depends_on=["b", "c"]),
            SkillStep(skill_name="b", depends_on=["a"]),
            SkillStep(skill_name="c", depends_on=["a"]),
            SkillStep(skill_name="a"),
        ]
    )
    layers = dag.topological_layers()
    layer_names = [sorted(s.skill_name for s in layer) for layer in layers]
    assert layer_names == [["a"], ["b", "c"], ["d"]]


def test_dag_cycle_detection() -> None:
    dag = SkillDAG(
        [
            SkillStep(skill_name="a", depends_on=["b"]),
            SkillStep(skill_name="b", depends_on=["a"]),
        ]
    )
    with pytest.raises(ValueError, match="环"):
        dag.topological_layers()


async def test_dag_parallel_layer_execution() -> None:
    registry = make_registry("a", "b", "c", "d")
    orchestrator = SkillOrchestrator(registry, echo_executor)
    dag = SkillDAG(
        [
            SkillStep(skill_name="a"),
            SkillStep(skill_name="b", depends_on=["a"]),
            SkillStep(skill_name="c", depends_on=["a"]),
            SkillStep(skill_name="d", depends_on=["b", "c"]),
        ]
    )
    context: dict[str, Any] = {}
    results = await orchestrator.run_dag(dag, context)

    assert len(results) == 4
    assert all(r.success for r in results)
    assert set(context["results"]) == {"a", "b", "c", "d"}


async def test_dag_failure_blocks_downstream() -> None:
    registry = make_registry("a", "c", "d")  # b 未注册
    orchestrator = SkillOrchestrator(registry, echo_executor)
    dag = SkillDAG(
        [
            SkillStep(skill_name="a"),
            SkillStep(skill_name="b", depends_on=["a"]),
            SkillStep(skill_name="c", depends_on=["a"]),
            SkillStep(skill_name="d", depends_on=["b"]),
        ]
    )
    results = await orchestrator.run_dag(dag, {})
    by_name = {r.skill_name: r for r in results}

    assert by_name["a"].success is True
    assert by_name["b"].success is False
    assert by_name["c"].success is True
    assert by_name["d"].success is False
    assert "上游技能失败" in (by_name["d"].error or "")


async def test_dag_skip_on_failure_does_not_block() -> None:
    registry = make_registry("a", "c")  # b 未注册
    orchestrator = SkillOrchestrator(registry, echo_executor)
    dag = SkillDAG(
        [
            SkillStep(skill_name="a"),
            SkillStep(skill_name="b", depends_on=["a"], skip_on_failure=True),
            SkillStep(skill_name="c", depends_on=["b"]),
        ]
    )
    results = await orchestrator.run_dag(dag, {})
    by_name = {r.skill_name: r for r in results}

    assert by_name["b"].success is False
    assert by_name["c"].success is True  # b 标记跳过，不阻塞下游


# ---------------------------------------------------------------------------
# SkillEvolutionEngine
# ---------------------------------------------------------------------------


def make_record(session_id: str, success: bool = True) -> ExperienceRecord:
    return ExperienceRecord(
        session_id=session_id,
        messages=[{"role": "user", "content": "帮我搜索并总结资料"}],
        tool_calls=[
            {"tool": "search", "purpose": "检索资料"},
            {"tool": "summarize"},
        ],
        success=success,
        metadata={"skill_name": "search_and_summarize"},
    )


def test_extract_experience_failed_session_returns_none() -> None:
    engine = SkillEvolutionEngine(SkillRegistry())
    assert engine.extract_experience(make_record("s1", success=False)) is None


def test_extract_experience_no_tool_calls_returns_none() -> None:
    engine = SkillEvolutionEngine(SkillRegistry())
    record = ExperienceRecord(session_id="s1", messages=[], tool_calls=[], success=True)
    assert engine.extract_experience(record) is None


def test_extract_merge_and_promote_flow() -> None:
    registry = SkillRegistry()
    engine = SkillEvolutionEngine(registry, min_success_count=2, min_quality_score=0.6)

    first = engine.extract_experience(make_record("s1"))
    assert first is not None
    assert first.name == "search_and_summarize"
    assert first.steps == ["search: 检索资料", "调用工具 summarize"]
    assert first.success_count == 1

    # 未达阈值，promote 失败
    assert engine.promote("search_and_summarize") is None
    assert registry.get("search_and_summarize") is None

    # 第二次成功会话，合并累计
    second = engine.extract_experience(make_record("s2"))
    assert second is not None
    assert second.success_count == 2
    assert second.usage_count == 2
    assert second.quality_score == 1.0
    assert sorted(second.source_sessions) == ["s1", "s2"]
    assert len(engine.list_candidates()) == 1

    skill = engine.promote("search_and_summarize")
    assert skill is not None
    assert skill.source == SkillSource.LOCAL
    assert skill.config_schema["steps"] == second.steps
    assert registry.get("search_and_summarize") is not None


def test_promote_unknown_candidate_returns_none() -> None:
    engine = SkillEvolutionEngine(SkillRegistry())
    assert engine.promote("不存在") is None


def test_promote_applies_refiner() -> None:
    def refiner(candidate: CandidateSkill) -> CandidateSkill:
        return candidate.model_copy(update={"description": "精炼后的描述"})

    registry = SkillRegistry()
    engine = SkillEvolutionEngine(registry, min_success_count=1, refiner=refiner)
    engine.extract_experience(make_record("s1"))
    skill = engine.promote("search_and_summarize")
    assert skill is not None
    assert skill.description == "精炼后的描述"


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------


def test_local_file_backend_roundtrip(tmp_path: Path) -> None:
    backend = LocalFileBackend(str(tmp_path))
    skill = SkillDefinition(name="demo", description="演示技能", tags=["demo"])

    assert backend.publish(skill) is True
    assert (tmp_path / "demo.json").exists()

    fetched = backend.fetch_all()
    assert len(fetched) == 1
    assert fetched[0] == skill

    assert backend.remove("demo") is True
    assert backend.fetch_all() == []
    assert backend.remove("demo") is False


def test_registry_syncs_to_backend() -> None:
    backend = MemoryBackend()
    registry = SkillRegistry(backend=backend)
    skill = SkillDefinition(name="team-skill", description="团队技能")

    registry.register(skill)
    assert "team-skill" in backend.skills

    assert registry.uninstall("team-skill") is True
    assert "team-skill" not in backend.skills


def test_registry_sync_from_backend() -> None:
    backend = MemoryBackend()
    backend.skills["remote"] = SkillDefinition(name="remote", description="远端技能")

    registry = SkillRegistry(backend=backend)
    assert registry.sync_from_backend() == 1
    assert registry.get("remote") is not None

    # 无 backend 返回 0
    assert SkillRegistry().sync_from_backend() == 0


def test_registry_backend_failure_only_warns() -> None:
    class BrokenBackend(MemoryBackend):
        def publish(self, skill: SkillDefinition) -> bool:
            raise RuntimeError("后端不可用")

        def remove(self, skill_name: str) -> bool:
            raise RuntimeError("后端不可用")

    registry = SkillRegistry(backend=BrokenBackend())
    registry.register(SkillDefinition(name="x"))  # 不应抛出
    assert registry.get("x") is not None
    assert registry.uninstall("x") is True  # 不应抛出


def test_create_skill_backend_local(tmp_path: Path) -> None:
    backend = create_skill_backend("local", base_dir=str(tmp_path))
    assert isinstance(backend, LocalFileBackend)


def test_create_skill_backend_unknown() -> None:
    with pytest.raises(ValueError, match="不支持"):
        create_skill_backend("redis")


def test_nacos_backend_missing_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backends_module, "nacos", None)
    with pytest.raises(RuntimeError, match="nacos-sdk-python"):
        create_skill_backend("nacos", server_addresses="127.0.0.1:8848")
