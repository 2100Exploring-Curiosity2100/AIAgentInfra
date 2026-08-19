"""意图分析模块

提供双语意图分析，支持 STOP/CORRECTION/APPEND/CONTINUE 四种意图识别
"""
from .analyzer import IntentAnalyzer, IntentResult, IntentType

__all__ = ["IntentAnalyzer", "IntentType", "IntentResult"]
