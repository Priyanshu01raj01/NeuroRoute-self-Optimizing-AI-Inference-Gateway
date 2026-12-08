"""Prompt intent detection for the Playground chatbot.

Maps a user message to one of the four application modes:

* NeuroFast     - general / simple questions, quick answers, basic facts
* NeuroBalanced - detailed explanations, concepts, comparisons, general analysis
* NeuroCode     - programming, code generation, debugging, optimization, language questions
* NeuroReason   - complex logic, mathematics, multi-step and analytical problems

Deterministic and explainable: weighted pattern evidence per mode, plus the task type from the
existing `HeuristicAnalyzer`. Short follow-ups with no clear intent ("why?", "make it faster")
keep the previous turn's mode so the conversation stays with the same specialist.
"""
from __future__ import annotations

import re
from typing import Sequence

from app.core.schemas import ChatTurn, InferenceRequest, IntentDecision
from app.router.analyzer import HeuristicAnalyzer

FAST, BALANCED, CODE, REASON = "NeuroFast", "NeuroBalanced", "NeuroCode", "NeuroReason"
INTENT_LABEL = {FAST: "general question", BALANCED: "detailed explanation", CODE: "programming", REASON: "complex reasoning"}

# (pattern, weight, label). Patterns run against the lower-cased message.
_P = list[tuple[str, float, str]]
_CODE: _P = [
    (r"```", 4.0, "code block"),
    (r"\b(python|javascript|typescript|java|golang|rust|ruby|php|kotlin|swift|scala|perl|haskell|dart|lua|matlab|bash|shell script|powershell|c\+\+|c#|objective-c)\b|\bgo (code|program|lang)\b|\bin c\b",
     2.5, "programming language"),
    (r"\b(react|vue|angular|svelte|next\.?js|node\.?js|express|django|flask|fastapi|spring( boot)?|laravel|rails|\.net|pandas|numpy|tensorflow|pytorch|jquery|tailwind|redux|graphql)\b",
     2.5, "framework/library"),
    (r"\b(docker|kubernetes|k8s|git|github actions|ci/cd|nginx|terraform|webpack|vite|npm|pip|maven|gradle)\b", 1.8, "dev tooling"),
    (r"\b(sql|mysql|postgres(ql)?|mongodb|sqlite|redis)\b", 2.0, "database"),
    (r"\b(html|css|json|yaml|xml|regex|regular expression)\b", 1.6, "markup/format"),
    (r"\b(code|coding|program(ming)?|script|snippet|source code)\b", 2.0, "code"),
    (r"\b(function|method|class|variable|array|string|list comprehension|dictionary|hash ?map|linked list|pointer|loop|recursion|closure|lambda|async|await|promise|callback|hooks?|component|props|state management|object[- ]oriented|oop|interface|inheritance|polymorphism)\b",
     1.4, "programming concept"),
    (r"\b(bug|debug(ging)?|stack ?trace|traceback|exception|segfault|syntax error|compile[rd]?|runtime error|null pointer|undefined is not|typeerror|nameerror|valueerror|indexerror|keyerror|error:)\b", 2.2, "debugging"),
    (r"\b(refactor|optimi[sz]e (this|my|the) (code|function|query|script|loop)|time complexity|space complexity|big[- ]?o)\b", 2.4, "code optimization"),
    (r"\b(api|endpoint|rest(ful)?|sdk|backend|frontend|unit tests?|test cases?|cli)\b", 1.2, "software engineering"),
    (r"\b(write|create|build|implement|generate|code)\b.{0,40}\b(function|script|program|class|query|endpoint|app|api|component|algorithm|code)\b",
     2.5, "code generation request"),
    (r"\b(fix|debug|correct)\b.{0,30}\b(code|bug|error|function|script|this)\b", 2.0, "fix request"),
    (r"[{};]\s*$|=>|->|\bdef \w+\(|\bconsole\.log|\bprint\(|\bimport \w+|#include|\bpublic static\b", 2.5, "code syntax"),
]
_REASON: _P = [
    (r"\b(prove|proof|theorem|lemma|derive|derivation|deduce|deduction|infer)\b", 3.0, "proof/derivation"),
    (r"\b(solve|equation|integral|derivative|differentiate|integrate|limit of|matrix|eigen\w*|probability|combinatoric\w*|permutations?|combinations?|factorial|modulo|prime numbers?|geometry|algebra|calculus|statistics?)\b",
     2.6, "mathematics"),
    (r"\d+(\.\d+)?\s*[\+\-\*/\^×÷%]\s*\d+|\b\d+\s*x\s*\d+\b|[a-z]\s*\^\s*\d|\bx\s*[=+\-]\s*\d|\bsqrt\b", 2.4, "math expression"),
    (r"\b(puzzle|riddle|brain ?teaser|logic(al)? (problem|puzzle|question)|paradox|syllogism|knights and knaves)\b", 3.0, "logic puzzle"),
    (r"\b(logic(al)?|reasoning|reason through|think through)\b", 1.6, "logic"),
    (r"step[- ]by[- ]step|multi[- ]step|show (your|the) (work|steps)|work it out", 2.0, "multi-step"),
    (r"\b(analy[sz]e|analytical|evaluate)\b", 1.3, "analytical"),
    (r"\b(algorithm(ic)?|optimal|minimi[sz]e|maximi[sz]e|optimi[sz]ation problem|game theory|dynamic programming)\b", 1.6, "algorithmic"),
    (r"\b(complex|complicated|non[- ]trivial|hard|difficult|tricky)\b", 0.9, "complexity"),
    (r"\b(how many|how much|how long|what is the probability|at what time|what time will)\b.{0,120}\d", 1.6, "quantitative question"),
    (r"\bif\b.{0,150}\b(then|how many|how much|what|when|which|who)\b", 1.0, "conditional problem"),
]
_BALANCED: _P = [
    (r"\b(in detail|detailed|in[- ]depth|thorough(ly)?|comprehensive(ly)?|elaborate|deep dive)\b", 2.6, "detail requested"),
    (r"\b(compare|comparison|contrast|difference between|differences between|differ from|versus|vs\.?)\b", 2.6, "comparison"),
    (r"\b(pros and cons|advantages and disadvantages|benefits and drawbacks|trade-?offs?|strengths and weaknesses)\b", 2.4, "trade-offs"),
    (r"\b(explain|describe|discuss|walk me through|help me understand|overview of)\b", 1.3, "explanation"),
    (r"\b(concept|theory|principle|philosophy|framework|mechanism|implications?|impact of|role of|significance of|history of|evolution of)\b", 1.5, "conceptual"),
    (r"\bhow (does|do|did|is|are|can|could|would)\b.{0,80}\b(work|affect|influence|happen|impact|relate)\b", 2.0, "how it works"),
    (r"^why\b|\bwhy (does|do|is|are|did|was|were|would)\b", 1.4, "why question"),
    (r"\b(summari[sz]e|summary|tl;?dr|key points|outline)\b", 2.0, "summary"),
    (r"\b(essay|article|report|poem|story|letter|blog post)\b", 1.8, "long-form writing"),
    (r"\b(analysis of|assess|critique|review)\b", 1.4, "general analysis"),
]
_FAST: _P = [
    (r"^(hi|hello|hey|thanks|thank you|good (morning|evening|afternoon))\b", 3.0, "greeting"),
    (r"^(what|who|when|where|which) (is|are|was|were)\b", 1.6, "simple wh-question"),
    (r"\b(define|definition of|meaning of|stand for|full form)\b", 1.6, "definition"),
    (r"\b(capital of|population of|how old|what year|what day|what date|convert)\b", 1.6, "basic fact"),
    (r"\b(quick(ly)?|brief(ly)?|short answer|in one (sentence|line|word)|one-liner|tl;dr version|yes or no)\b", 1.8, "quick answer"),
    (r"\b(translate)\b", 1.4, "translation"),
]

# Analyzer task type → mode it supports (re-uses the gateway's existing request analysis).
_TASK_MODE = {
    "coding": CODE, "reasoning": REASON, "data_analysis": REASON,
    "summarization": BALANCED, "creative": BALANCED, "long_context": BALANCED,
    "question_answering": FAST, "classification": FAST, "translation": FAST, "general": FAST,
}
# Minimum evidence before a specialist mode wins over NeuroFast.
_THRESHOLD = {CODE: 2.4, REASON: 2.6, BALANCED: 2.4}
_PRIORITY = [CODE, REASON, BALANCED]  # tie-break order

_FOLLOW_UP = re.compile(
    r"^(and|also|but|so|then|now|ok(ay)?|what about|how about|why|why not|really|can you|could you|please|more|another|again|"
    r"continue|go on|elaborate|explain (it|that|this|more)|make it|show me|give me|add|change|use|what if|example|it|that|this|those)\b"
    r"|\b(it|that|this|those|them|above|previous|same|instead)\b"
)


def _apply(patterns: _P, text: str, score: dict[str, float], mode: str, signals: list[str]) -> None:
    for pat, weight, label in patterns:
        if re.search(pat, text, flags=re.MULTILINE):
            score[mode] += weight
            signals.append(f"{label} → {mode} (+{weight:g})")


class IntentDetector:
    name = "intent-v1"

    def __init__(self) -> None:
        self.analyzer = HeuristicAnalyzer()

    def detect(self, message: str, history: Sequence[ChatTurn] = ()) -> IntentDecision:
        low = message.strip().lower()
        words = len(re.findall(r"\w+", low))
        score = {FAST: 0.0, BALANCED: 0.0, CODE: 0.0, REASON: 0.0}
        signals: list[str] = []

        _apply(_CODE, low, score, CODE, signals)
        _apply(_REASON, low, score, REASON, signals)
        _apply(_BALANCED, low, score, BALANCED, signals)
        _apply(_FAST, low, score, FAST, signals)
        if re.search(r"[{};]\s*\n|\n {2,}\S", message):  # multi-line code pasted in
            score[CODE] += 2.5
            signals.append("pasted code structure → NeuroCode (+2.5)")

        numbers = len(re.findall(r"\b\d+(\.\d+)?\b", low))
        if numbers >= 2 and words >= 15 and score[CODE] < 2.4:  # quantitative word problem
            score[REASON] += 2.4
            signals.append(f"word problem with {numbers} quantities → NeuroReason (+2.4)")

        analysis = self.analyzer.analyze(InferenceRequest(prompt=message[:20_000]))
        task_mode = _TASK_MODE.get(analysis.task_type, FAST)
        score[task_mode] += 1.0
        signals.append(f"request analysis task={analysis.task_type} → {task_mode} (+1)")
        if analysis.complexity >= 0.6 and task_mode != FAST:
            score[task_mode] += 0.8
            signals.append(f"high complexity {analysis.complexity:.2f} → {task_mode} (+0.8)")

        if words <= 12:
            score[FAST] += 1.5
            signals.append(f"short prompt ({words} words) → NeuroFast (+1.5)")
        elif words >= 60:
            score[BALANCED] += 1.0
            signals.append(f"long prompt ({words} words) → NeuroBalanced (+1)")

        winners = [m for m in _PRIORITY if score[m] >= _THRESHOLD[m]]
        mode = max(winners, key=lambda m: (score[m], -_PRIORITY.index(m))) if winners else FAST
        # A short follow-up without a clear specialist intent keeps the previous specialist.
        follow_up = False
        prev = next((t.mode for t in reversed(history) if t.role == "assistant" and t.mode), None)
        if prev in INTENT_LABEL and prev != mode and not winners and words <= 15 and _FOLLOW_UP.search(low):
            mode, follow_up = prev, True
            signals.append(f"follow-up to previous answer → keeps {prev}")

        total = sum(score.values()) or 1.0
        confidence = 1.0 if follow_up else score[mode] / total
        return IntentDecision(
            mode=mode,
            intent=INTENT_LABEL[mode] + (" (follow-up)" if follow_up else ""),
            confidence=round(confidence, 3),
            scores={k: round(v, 2) for k, v in score.items()},
            signals=signals,
            follow_up=follow_up,
        )
