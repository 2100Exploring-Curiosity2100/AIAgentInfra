"""灰度发布模块

提供特性开关（Feature Flag）与金丝雀发布（Canary Release）能力
"""
from .canary import (
    CANARY_VARIANT,
    STABLE_VARIANT,
    CanaryConfig,
    CanaryController,
    CanaryStatus,
)
from .feature_flag import FeatureFlag, FeatureFlagStore

__all__ = [
    "CANARY_VARIANT",
    "STABLE_VARIANT",
    "CanaryConfig",
    "CanaryController",
    "CanaryStatus",
    "FeatureFlag",
    "FeatureFlagStore",
]
