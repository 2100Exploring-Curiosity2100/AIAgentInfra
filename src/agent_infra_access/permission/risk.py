from typing import Any

import structlog

from .models import RiskLevel, RiskTolerance, RiskToleranceConfig

logger = structlog.get_logger(__name__)


class RiskAssessor:
    """风险评估器

    评估操作的风险等级，并根据风险容忍度配置决定是否需要确认
    """

    def __init__(self, config: RiskToleranceConfig | None = None):
        self._config = config or RiskToleranceConfig()
        self._risk_rules: list[dict[str, Any]] = []

    @property
    def config(self) -> RiskToleranceConfig:
        """获取配置"""
        return self._config

    def update_config(self, config: RiskToleranceConfig) -> None:
        """更新配置

        Args:
            config: 新的配置
        """
        self._config = config

    def register_risk_rule(
        self,
        name: str,
        risk_score: int,
        risk_factors: dict[str, Any] | None = None,
    ) -> None:
        """注册风险规则

        Args:
            name: 规则名称
            risk_score: 风险分数 (0-100)
            risk_factors: 风险因素
        """
        self._risk_rules.append({
            "name": name,
            "score": risk_score,
            "factors": risk_factors or {},
        })
        logger.debug("风险规则已注册", name=name, score=risk_score)

    def assess(
        self, operation: str, context: dict[str, Any] | None = None
    ) -> tuple[RiskLevel, int]:
        """评估操作风险

        Args:
            operation: 操作类型
            context: 上下文信息

        Returns:
            (风险等级, 风险分数)
        """
        base_score = self._calculate_base_score(operation)

        context_score = 0
        if context:
            context_score = self._calculate_context_score(context)

        total_score = min(100, base_score + context_score)

        risk_level = self._score_to_level(total_score)

        logger.debug(
            "风险评估完成",
            operation=operation,
            base_score=base_score,
            context_score=context_score,
            total_score=total_score,
            level=risk_level.value,
        )

        return risk_level, total_score

    def _calculate_base_score(self, operation: str) -> int:
        """计算基础风险分数

        Args:
            operation: 操作类型

        Returns:
            基础分数
        """
        high_risk_operations = {
            "delete_file": 80,
            "execute_command": 85,
            "drop_table": 90,
            "kill_process": 75,
            "modify_config": 60,
            "deploy": 70,
            "rollback": 65,
        }

        medium_risk_operations = {
            "read_file": 20,
            "write_file": 40,
            "create_resource": 30,
            "update_record": 35,
            "restart_service": 50,
        }

        if operation in high_risk_operations:
            return high_risk_operations[operation]
        elif operation in medium_risk_operations:
            return medium_risk_operations[operation]
        else:
            return 25

    def _calculate_context_score(self, context: dict[str, Any]) -> int:
        """根据上下文计算额外风险分数

        Args:
            context: 上下文信息

        Returns:
            额外分数
        """
        score = 0

        if context.get("is_production"):
            score += 20

        if context.get("has_backup") is False:
            score += 15

        if context.get("scope") == "batch":
            score += 10

        if context.get("authenticated") is False:
            score += 25

        return score

    def _score_to_level(self, score: int) -> RiskLevel:
        """将分数转换为风险等级

        Args:
            score: 风险分数

        Returns:
            风险等级
        """
        if score >= self._config.critical_risk_threshold:
            return RiskLevel.CRITICAL
        elif score >= self._config.high_risk_threshold:
            return RiskLevel.HIGH
        elif score >= 40:
            return RiskLevel.MEDIUM
        else:
            return RiskLevel.LOW

    def requires_confirmation(
        self,
        operation: str,
        user_tolerance: RiskTolerance,
        context: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        """判断操作是否需要确认

        Args:
            operation: 操作类型
            user_tolerance: 用户风险容忍度
            context: 上下文信息

        Returns:
            (是否需要确认, 原因)
        """
        risk_level, risk_score = self.assess(operation, context)

        if user_tolerance.auto_deny and risk_level in [RiskLevel.HIGH, RiskLevel.CRITICAL]:
            return True, f"自动拒绝高风险操作: {operation} (风险分数: {risk_score})"

        required_level = user_tolerance.risk_level
        level_hierarchy = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]

        if risk_level in level_hierarchy:
            required_index = level_hierarchy.index(required_level)
            current_index = level_hierarchy.index(risk_level)

            if current_index > required_index:
                return True, f"操作需要确认: {operation} (风险等级: {risk_level.value})"

        high_levels = [RiskLevel.HIGH, RiskLevel.CRITICAL]
        if user_tolerance.requires_confirmation and risk_level in high_levels:
            return True, f"高风险操作需要确认: {operation}"

        return False, ""

    def evaluate_all_rules(
        self,
        operation: str,
        context: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """评估所有匹配的风险规则

        Args:
            operation: 操作类型
            context: 上下文信息

        Returns:
            匹配的风险规则列表
        """
        matched = []

        for rule in self._risk_rules:
            if operation == rule.get("name") or operation.startswith(rule.get("name", "")):
                matched.append(rule)

        return matched
