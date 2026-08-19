from collections.abc import Callable
from typing import Any

import structlog
from pydantic import BaseModel, Field

from ..models import SkillDefinition, SkillSource
from .registry import SkillRegistry

logger = structlog.get_logger(__name__)


class ExperienceRecord(BaseModel):
    """会话经验记录，作为技能演化的原始输入"""
    session_id: str = Field(..., description="会话ID")
    messages: list[dict[str, Any]] = Field(default_factory=list, description="会话消息列表")
    tool_calls: list[dict[str, Any]] = Field(default_factory=list, description="工具调用轨迹")
    success: bool = Field(..., description="会话是否成功")
    metadata: dict[str, Any] = Field(default_factory=dict, description="元数据")


class CandidateSkill(BaseModel):
    """候选技能，从多个会话经验中提炼合并而来"""
    name: str = Field(..., description="候选技能名称")
    description: str = Field(default="", description="候选技能描述")
    steps: list[str] = Field(default_factory=list, description="技能步骤序列")
    tags: list[str] = Field(default_factory=list, description="标签列表")
    source_sessions: list[str] = Field(default_factory=list, description="来源会话ID列表")
    success_count: int = Field(default=0, description="成功次数")
    usage_count: int = Field(default=0, description="使用次数")
    quality_score: float = Field(default=0.0, description="质量分（成功率）")


class SkillEvolutionEngine:
    """技能演化引擎，SkillClaw 模式：经验从会话中产生并提炼为技能"""

    def __init__(
        self,
        registry: SkillRegistry,
        min_success_count: int = 2,
        min_quality_score: float = 0.6,
        refiner: Callable[[CandidateSkill], CandidateSkill] | None = None,
    ):
        self._registry = registry
        self._min_success_count = min_success_count
        self._min_quality_score = min_quality_score
        self._refiner = refiner
        self._candidates: dict[str, CandidateSkill] = {}

    def extract_experience(self, record: ExperienceRecord) -> CandidateSkill | None:
        """从会话经验中提炼候选技能（规则版），失败会话或无工具调用返回 None"""
        if not record.success:
            logger.info("会话未成功，跳过经验提炼", session_id=record.session_id)
            return None
        if not record.tool_calls:
            logger.info("会话无工具调用轨迹，跳过经验提炼", session_id=record.session_id)
            return None

        steps = [self._describe_tool_call(call) for call in record.tool_calls]
        tool_names = [self._tool_name(call) for call in record.tool_calls]
        name = str(record.metadata.get("skill_name", "")) or "_".join(
            dict.fromkeys(tool_names)
        ) or f"skill_{record.session_id}"
        description = self._extract_description(record)
        tags = sorted(dict.fromkeys(tool_names))

        candidate = CandidateSkill(
            name=name,
            description=description,
            steps=steps,
            tags=tags,
            source_sessions=[record.session_id],
            success_count=1,
            usage_count=1,
            quality_score=1.0,
        )
        merged = self._merge_candidate(candidate)
        logger.info(
            "经验提炼完成",
            session_id=record.session_id,
            skill_name=merged.name,
            success_count=merged.success_count,
            quality_score=merged.quality_score,
        )
        return merged

    def promote(self, name: str) -> SkillDefinition | None:
        """将达到阈值的候选技能注册进 registry，成功返回技能定义"""
        candidate = self._candidates.get(name)
        if candidate is None:
            logger.warning("候选技能不存在，无法晋升", skill_name=name)
            return None
        if candidate.success_count < self._min_success_count:
            logger.info(
                "候选技能成功次数未达阈值",
                skill_name=name,
                success_count=candidate.success_count,
                required=self._min_success_count,
            )
            return None
        if candidate.quality_score < self._min_quality_score:
            logger.info(
                "候选技能质量分未达阈值",
                skill_name=name,
                quality_score=candidate.quality_score,
                required=self._min_quality_score,
            )
            return None

        if self._refiner is not None:
            candidate = self._refiner(candidate)
            self._candidates[name] = candidate

        skill = SkillDefinition(
            name=candidate.name,
            description=candidate.description,
            source=SkillSource.LOCAL,
            config_schema={"steps": candidate.steps},
            tags=candidate.tags,
        )
        self._registry.register(skill)
        logger.info("候选技能晋升成功", skill_name=candidate.name)
        return skill

    def list_candidates(self) -> list[CandidateSkill]:
        """列出全部候选技能"""
        return list(self._candidates.values())

    def _merge_candidate(self, candidate: CandidateSkill) -> CandidateSkill:
        """按名称合并候选技能，累计计数并重算质量分"""
        existing = self._candidates.get(candidate.name)
        if existing is None:
            self._candidates[candidate.name] = candidate
            return candidate
        existing.success_count += candidate.success_count
        existing.usage_count += candidate.usage_count
        existing.source_sessions.extend(
            sid for sid in candidate.source_sessions if sid not in existing.source_sessions
        )
        existing.tags = sorted(dict.fromkeys(existing.tags + candidate.tags))
        if len(candidate.steps) > len(existing.steps):
            existing.steps = candidate.steps
        if candidate.description and not existing.description:
            existing.description = candidate.description
        existing.quality_score = (
            existing.success_count / existing.usage_count if existing.usage_count else 0.0
        )
        return existing

    @staticmethod
    def _tool_name(call: dict[str, Any]) -> str:
        """从工具调用记录中提取工具名"""
        return str(call.get("tool", call.get("name", "unknown")))

    def _describe_tool_call(self, call: dict[str, Any]) -> str:
        """将单次工具调用转为步骤描述"""
        tool = self._tool_name(call)
        purpose = call.get("purpose") or call.get("description")
        return f"{tool}: {purpose}" if purpose else f"调用工具 {tool}"

    @staticmethod
    def _extract_description(record: ExperienceRecord) -> str:
        """从会话消息中提取技能描述（取首条用户消息）"""
        for message in record.messages:
            if message.get("role") == "user":
                content = str(message.get("content", "")).strip()
                if content:
                    return content[:200]
        return f"从会话 {record.session_id} 提炼的技能"
