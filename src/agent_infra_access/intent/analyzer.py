import re
from enum import Enum

from pydantic import BaseModel


class IntentType(str, Enum):
    """用户意图类型枚举"""
    STOP = "stop"
    CORRECTION = "correction"
    APPEND = "append"
    CONTINUE = "continue"
    UNKNOWN = "unknown"


class IntentResult(BaseModel):
    """意图分析结果"""
    intent: IntentType = IntentType.UNKNOWN
    confidence: float = 0.0
    original_text: str = ""
    parameters: dict = {}
    matched_keywords: list[str] = []


class IntentAnalyzer:
    """双语意图分析器

    支持中文和英文的规则匹配，实现以下意图识别：
    - STOP: 停止当前操作
    - CORRECTION: 更正之前的输入
    - APPEND: 追加更多内容
    - CONTINUE: 继续之前的操作
    """

    STOP_PATTERNS_CN = [
        r"停止", r"取消", r"停下", r"终止", r"算了",
        r"不做了", r"结束", r"中断", r"退出", r"终止当前",
    ]
    STOP_PATTERNS_EN = [
        r"\bstop\b", r"\bcancel\b", r"\bquit\b", r"\bexit\b",
        r"\babort\b", r"\bbreak\b", r"\bhold on\b", r"\bwait\b",
    ]

    CORRECTION_PATTERNS_CN = [
        r"不是", r"更正", r"修改", r"更正为", r"应该是",
        r"纠正", r"改一下", r"不对", r"我说错了",
    ]
    CORRECTION_PATTERNS_EN = [
        r"\bno\b", r"\bcorrection\b", r"\bfix\b", r"\bchange\b",
        r"\bwrong\b", r"\bactually\b", r"\bI meant\b",
    ]

    APPEND_PATTERNS_CN = [
        r"还有", r"另外", r"补充", r"追加", r"加上",
        r"并且", r"还有一点", r"再补充",
    ]
    APPEND_PATTERNS_EN = [
        r"\balso\b", r"\badditionally\b", r"\bplus\b", r"\bappend\b",
        r"\bfurthermore\b", r"\bmoreover\b", r"\band also\b",
    ]

    CONTINUE_PATTERNS_CN = [
        r"继续", r"接着", r"然后", r"下一步", r"继续吧",
        r"go on", r"请继续",
    ]
    CONTINUE_PATTERNS_EN = [
        r"\bcontinue\b", r"\bgo on\b", r"\bproceed\b", r"\bnext\b",
        r"\bkeep going\b", r"\bcarry on\b",
    ]

    def __init__(self):
        self._stop_patterns_cn = [re.compile(p) for p in self.STOP_PATTERNS_CN]
        self._stop_patterns_en = [re.compile(p, re.IGNORECASE) for p in self.STOP_PATTERNS_EN]
        self._correction_patterns_cn = [re.compile(p) for p in self.CORRECTION_PATTERNS_CN]
        self._correction_patterns_en = [
            re.compile(p, re.IGNORECASE) for p in self.CORRECTION_PATTERNS_EN
        ]
        self._append_patterns_cn = [re.compile(p) for p in self.APPEND_PATTERNS_CN]
        self._append_patterns_en = [re.compile(p, re.IGNORECASE) for p in self.APPEND_PATTERNS_EN]
        self._continue_patterns_cn = [re.compile(p) for p in self.CONTINUE_PATTERNS_CN]
        self._continue_patterns_en = [
            re.compile(p, re.IGNORECASE) for p in self.CONTINUE_PATTERNS_EN
        ]

    def analyze(self, text: str) -> IntentResult:
        """分析用户输入，识别意图

        Args:
            text: 用户输入文本

        Returns:
            IntentResult: 意图分析结果
        """
        if not text or not text.strip():
            return IntentResult(
                intent=IntentType.UNKNOWN,
                confidence=0.0,
                original_text=text or "",
                parameters={},
                matched_keywords=[],
            )

        text = text.strip()

        if self._match_intent(text, self._stop_patterns_cn, self._stop_patterns_en):
            return self._create_result(IntentType.STOP, text)

        if self._match_intent(text, self._correction_patterns_cn, self._correction_patterns_en):
            return self._create_result(IntentType.CORRECTION, text)

        if self._match_intent(text, self._append_patterns_cn, self._append_patterns_en):
            return self._create_result(IntentType.APPEND, text)

        if self._match_intent(text, self._continue_patterns_cn, self._continue_patterns_en):
            return self._create_result(IntentType.CONTINUE, text)

        return IntentResult(
            intent=IntentType.UNKNOWN,
            confidence=0.5,
            original_text=text,
            parameters={},
            matched_keywords=[],
        )

    def _match_intent(
        self,
        text: str,
        cn_patterns: list[re.Pattern],
        en_patterns: list[re.Pattern],
    ) -> bool:
        """匹配意图模式"""
        for pattern in cn_patterns:
            if pattern.search(text):
                return True
        for pattern in en_patterns:
            if pattern.search(text):
                return True
        return False

    def _create_result(self, intent: IntentType, text: str) -> IntentResult:
        """创建意图分析结果"""
        return IntentResult(
            intent=intent,
            confidence=0.9,
            original_text=text,
            parameters={},
            matched_keywords=[text],
        )
