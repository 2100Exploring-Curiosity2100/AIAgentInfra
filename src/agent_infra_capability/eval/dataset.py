"""评测数据集

提供 EvalDataset：支持从 JSON/JSONL 文件加载评测用例（用 EvalCase 模型校验），
以及 from_list() 构造。
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import structlog

from .base import EvalCase

logger = structlog.get_logger(__name__)


class EvalDataset:
    """评测数据集，持有一组经过校验的评测用例"""

    def __init__(self, cases: list[EvalCase] | None = None, name: str = "default") -> None:
        self._cases = list(cases or [])
        self._name = name

    @property
    def name(self) -> str:
        """获取数据集名称"""
        return self._name

    @property
    def cases(self) -> list[EvalCase]:
        """获取全部评测用例"""
        return list(self._cases)

    def __len__(self) -> int:
        return len(self._cases)

    def __iter__(self) -> Iterator[EvalCase]:
        return iter(self._cases)

    def add_case(self, case: EvalCase) -> None:
        """追加一个评测用例"""
        self._cases.append(case)

    @classmethod
    def from_list(
        cls, items: list[dict[str, Any] | EvalCase], name: str = "default"
    ) -> "EvalDataset":
        """从字典/EvalCase 列表构造数据集，字典项经 EvalCase 模型校验"""
        cases = [
            item if isinstance(item, EvalCase) else EvalCase.model_validate(item)
            for item in items
        ]
        return cls(cases=cases, name=name)

    @classmethod
    def from_json(cls, path: str | Path, name: str | None = None) -> "EvalDataset":
        """从 JSON 文件加载数据集（顶层为用例数组）"""
        file_path = Path(path)
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError(f"JSON 数据集顶层必须为数组: {file_path}")
        dataset = cls.from_list(data, name=name or file_path.stem)
        logger.info("加载JSON数据集", path=str(file_path), case_count=len(dataset))
        return dataset

    @classmethod
    def from_jsonl(cls, path: str | Path, name: str | None = None) -> "EvalDataset":
        """从 JSONL 文件加载数据集（每行一个用例对象）"""
        file_path = Path(path)
        items: list[dict[str, Any] | EvalCase] = []
        for line_no, line in enumerate(
            file_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            stripped = line.strip()
            if not stripped:
                continue
            obj = json.loads(stripped)
            if not isinstance(obj, dict):
                raise ValueError(f"JSONL 第{line_no}行必须为对象: {file_path}")
            items.append(obj)
        dataset = cls.from_list(items, name=name or file_path.stem)
        logger.info("加载JSONL数据集", path=str(file_path), case_count=len(dataset))
        return dataset

    @classmethod
    def load(cls, path: str | Path, name: str | None = None) -> "EvalDataset":
        """根据文件后缀自动选择 JSON/JSONL 加载方式"""
        file_path = Path(path)
        if file_path.suffix == ".jsonl":
            return cls.from_jsonl(file_path, name=name)
        return cls.from_json(file_path, name=name)
