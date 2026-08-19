import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import structlog

from ..models import SkillDefinition

try:
    import nacos  # type: ignore[import-not-found]
except ImportError:
    nacos = None

logger = structlog.get_logger(__name__)


class SkillRegistryBackend(ABC):
    """技能注册中心后端抽象，用于团队级技能共享"""

    @abstractmethod
    def publish(self, skill: SkillDefinition) -> bool:
        """发布技能到后端"""

    @abstractmethod
    def remove(self, skill_name: str) -> bool:
        """从后端移除技能"""

    @abstractmethod
    def fetch_all(self) -> list[SkillDefinition]:
        """拉取后端全部技能定义"""


class LocalFileBackend(SkillRegistryBackend):
    """本地文件后端，每个技能持久化为一个 JSON 文件"""

    def __init__(self, base_dir: str):
        self._base_dir = Path(base_dir)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def _skill_path(self, skill_name: str) -> Path:
        return self._base_dir / f"{skill_name}.json"

    def publish(self, skill: SkillDefinition) -> bool:
        """将技能写入 JSON 文件"""
        try:
            self._skill_path(skill.name).write_text(skill.model_dump_json(), encoding="utf-8")
            logger.info("技能已发布到本地文件后端", skill_name=skill.name)
            return True
        except OSError as exc:
            logger.warning("技能发布到本地文件后端失败", skill_name=skill.name, error=str(exc))
            return False

    def remove(self, skill_name: str) -> bool:
        """删除技能对应的 JSON 文件"""
        path = self._skill_path(skill_name)
        if not path.exists():
            logger.warning("本地文件后端不存在该技能", skill_name=skill_name)
            return False
        path.unlink()
        logger.info("技能已从本地文件后端移除", skill_name=skill_name)
        return True

    def fetch_all(self) -> list[SkillDefinition]:
        """读取目录下全部技能 JSON 文件"""
        skills: list[SkillDefinition] = []
        for path in sorted(self._base_dir.glob("*.json")):
            try:
                skills.append(
                    SkillDefinition.model_validate_json(path.read_text(encoding="utf-8"))
                )
            except ValueError as exc:
                logger.warning("技能文件解析失败，已跳过", path=str(path), error=str(exc))
        return skills


class NacosBackend(SkillRegistryBackend):
    """Nacos 配置中心后端，以配置项方式共享团队技能"""

    INDEX_DATA_ID = "__skill_index__"

    def __init__(self, server_addresses: str, namespace: str = "", group: str = "AGENT_SKILLS"):
        if nacos is None:
            raise RuntimeError("需要安装 nacos-sdk-python: pip install agent-infra[skills]")
        self._group = group
        self._client = nacos.NacosClient(server_addresses, namespace=namespace)

    def _load_index(self) -> list[str]:
        """读取技能名称索引配置"""
        content = self._client.get_config(self.INDEX_DATA_ID, self._group)
        if not content:
            return []
        try:
            names = json.loads(content)
            return [str(name) for name in names] if isinstance(names, list) else []
        except json.JSONDecodeError:
            logger.warning("Nacos技能索引解析失败", content=content)
            return []

    def _save_index(self, names: list[str]) -> None:
        """写回技能名称索引配置"""
        self._client.publish_config(
            self.INDEX_DATA_ID, self._group, json.dumps(names, ensure_ascii=False)
        )

    def publish(self, skill: SkillDefinition) -> bool:
        """发布技能配置并更新索引"""
        ok = bool(
            self._client.publish_config(skill.name, self._group, skill.model_dump_json())
        )
        if ok:
            names = self._load_index()
            if skill.name not in names:
                names.append(skill.name)
                self._save_index(names)
            logger.info("技能已发布到Nacos后端", skill_name=skill.name, group=self._group)
        else:
            logger.warning("技能发布到Nacos后端失败", skill_name=skill.name)
        return ok

    def remove(self, skill_name: str) -> bool:
        """移除技能配置并更新索引"""
        ok = bool(self._client.remove_config(skill_name, self._group))
        if ok:
            names = self._load_index()
            if skill_name in names:
                names.remove(skill_name)
                self._save_index(names)
            logger.info("技能已从Nacos后端移除", skill_name=skill_name)
        else:
            logger.warning("从Nacos后端移除技能失败", skill_name=skill_name)
        return ok

    def fetch_all(self) -> list[SkillDefinition]:
        """按索引清单逐个拉取技能配置"""
        skills: list[SkillDefinition] = []
        for name in self._load_index():
            content = self._client.get_config(name, self._group)
            if not content:
                logger.warning("Nacos技能配置缺失，已跳过", skill_name=name)
                continue
            try:
                skills.append(SkillDefinition.model_validate_json(content))
            except ValueError as exc:
                logger.warning("Nacos技能配置解析失败，已跳过", skill_name=name, error=str(exc))
        return skills


def create_skill_backend(backend: str = "local", **kwargs: Any) -> SkillRegistryBackend:
    """技能后端工厂，支持 local 与 nacos"""
    backend_lower = backend.lower()
    if backend_lower == "local":
        return LocalFileBackend(**kwargs)
    if backend_lower == "nacos":
        return NacosBackend(**kwargs)
    raise ValueError(f"不支持的技能后端类型: {backend}")
