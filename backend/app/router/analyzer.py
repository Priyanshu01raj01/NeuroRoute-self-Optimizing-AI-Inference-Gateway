"""Request analysis.

`RequestAnalyzer` is the interface; `HeuristicAnalyzer` is a deterministic, dependency-free
implementation (keyword/structure heuristics) so the system runs without API keys. An
LLM-based classifier can replace it by implementing the same `analyze()` method.
"""
from __future__ import annotations

import math
import re
from typing import Protocol

from app.core.schemas import InferenceRequest, RequestAnalysis, RoutingMode
from app.models.quality import clip01

_KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "coding": [
        (r"```", 2.5), (r"\bdef\b", 1.5), (r"\bfunction\b", 1.5), (r"\bpython\b", 1.5), (r"\bjavascript\b|\btypescript\b", 1.5),
        (r"\bjava\b|\bgolang\b|\brust\b|\bc\+\+|\bc#", 1.2), (r"\bcode\b|\bcoding\b", 1.2), (r"\bimplement", 1.0),
        (r"\bbug\b|\bdebug", 1.2), (r"\brefactor", 1.4), (r"\bregex\b", 1.2), (r"\bsql\b|\bquery\b", 0.8),
        (r"\bscript\b", 0.9), (r"\bclass\b|\bmethod\b", 0.6), (r"\bunit tests?\b", 1.2), (r"\bcompile|\bstack trace|\bexception\b", 1.0),
        (r"\bapi endpoint|\brest api\b", 0.8),
    ],
    "reasoning": [
        (r"\banaly[sz]e\b|\banalysis\b", 1.0), (r"\bprove\b|\bproof\b", 1.6), (r"\bwhy\b", 0.5), (r"\breason(ing)?\b", 1.0),
        (r"step[- ]by[- ]step", 1.2), (r"\blogic(al)?\b", 1.0), (r"\bpuzzle\b|\briddle\b", 1.4), (r"\balgorithm(ic)?\b", 1.2),
        (r"\bcomplex\b", 0.8), (r"\btrade-?offs?\b", 1.0), (r"\bderive\b|\bderivation\b", 1.2), (r"\boptimi[sz]", 0.6),
        (r"\bevaluate\b|\bcompare\b", 0.6), (r"\bdeduce|\binfer\b", 1.0), (r"\bmath(ematical)?\b|\bequation\b|\btheorem\b", 1.2),
        (r"\bplan\b|\bstrategy\b", 0.5),
    ],
    "summarization": [
        (r"\bsummari[sz]e|\bsummary\b", 2.5), (r"\btl;?dr\b", 2.5), (r"\bcondense\b", 1.5), (r"\bkey points\b", 1.5), (r"\bgist\b", 1.5),
    ],
    "translation": [
        (r"\btranslat", 2.5),
        (r"\b(in|into|to) (french|spanish|german|hindi|japanese|chinese|italian|portuguese|arabic|korean)\b", 1.5),
    ],
    "creative": [
        (r"\bpoem\b|\bhaiku\b|\bsonnet\b|\blimerick\b", 2.5), (r"\bstory\b|\bfiction\b|\bnarrative\b", 2.0), (r"\bsong\b|\blyrics\b", 2.0),
        (r"\bslogan\b|\btagline\b", 1.6), (r"\bcreative\b|\bimaginative\b", 1.4), (r"\bscreenplay\b|\bdialogue\b", 1.5),
    ],
    "data_analysis": [
        (r"\bdataset\b|\bdata set\b", 2.0), (r"\bcsv\b|\bspreadsheet\b", 1.5), (r"\bstatistic", 1.5), (r"\btrend", 1.0),
        (r"\bcorrelat", 1.5), (r"\bregression\b", 1.5), (r"\bmean\b|\bmedian\b|\bvariance\b|\bstd\b", 1.0), (r"\bmetrics?\b", 0.6),
        (r"\bdata\b", 0.6), (r"\bforecast", 1.2), (r"\bkpi\b|\bcohort\b", 1.2),
    ],
    "classification": [
        (r"\bclassify\b|\bclassification\b", 2.5), (r"\bcategori[sz]e\b", 2.0), (r"\blabel\b", 1.0), (r"\bsentiment\b", 2.0),
        (r"\bwhich category\b", 2.0), (r"\bspam or not\b|\bpositive or negative\b", 2.0),
    ],
    "question_answering": [
        (r"^(what|who|when|where|which|how|why|is|are|does|do|can)\b", 1.2), (r"\?\s*$", 0.8), (r"\bexplain\b", 1.0),
        (r"\bdefine\b|\bdefinition\b|\bmeaning of\b", 1.2), (r"\bwhat is\b|\bwhat are\b", 1.0),
    ],
}

_COMPLEXITY_BOOSTS = [
    (r"\bcomplex\b", 0.18), (r"\badvanced\b", 0.12), (r"\bdetailed\b|\bin[- ]depth\b|\bthorough", 0.12),
    (r"\bprove\b|\bproof\b|\brigorous", 0.15), (r"\boptimi[sz]", 0.08), (r"\barchitecture\b|\bdistributed\b|\bscalab", 0.10),
    (r"\bedge cases?\b", 0.08), (r"\bmulti[- ]step\b|\bstep[- ]by[- ]step\b", 0.10), (r"\bproduction\b", 0.06),
    (r"\bconcurren|\bthread[- ]safe|\block[- ]free", 0.12), (r"\btrade-?offs?\b", 0.08), (r"\banaly[sz]e\b", 0.08),
]
_SIMPLE_MARKERS = [r"\bsimple\b", r"\bbrief(ly)?\b", r"\bquick(ly)?\b", r"\bone sentence\b", r"\bshort\b", r"\beli5\b"]
_LATENCY_MARKERS = [r"\bquick(ly)?\b", r"\bfast\b", r"\basap\b", r"\breal[- ]time\b", r"\bimmediately\b", r"\burgent", r"\bbrief(ly)?\b"]
_COST_MARKERS = [r"\bcheap(ly)?\b", r"\bbudget\b", r"\blow[- ]cost\b", r"\binexpensive\b", r"\bbulk\b", r"\bbatch\b"]
_QUALITY_MARKERS = [r"\baccurate|\baccuracy\b", r"\bprecise|\bprecision\b", r"\bcritical\b", r"\bproduction\b", r"\bcorrect(ness)?\b", r"\bhigh[- ]quality\b", r"\bcareful(ly)?\b"]

_TASK_BASE_COMPLEXITY = {
    "reasoning": 0.35, "coding": 0.22, "data_analysis": 0.25, "long_context": 0.30, "summarization": 0.10,
    "translation": 0.08, "creative": 0.15, "classification": 0.02, "question_answering": 0.02, "general": 0.05,
}
_TASK_BASE_REASONING = {
    "reasoning": 0.62, "data_analysis": 0.48, "coding": 0.40, "long_context": 0.35, "summarization": 0.18,
    "translation": 0.12, "creative": 0.15, "classification": 0.12, "question_answering": 0.18, "general": 0.18,
}
_TASK_OUTPUT_TOKENS = {
    "question_answering": 140, "coding": 320, "reasoning": 520, "summarization": 180, "translation": 0, "creative": 380,
    "data_analysis": 420, "classification": 24, "long_context": 450, "general": 220,
}

LONG_CONTEXT_TOKENS = 6_000


class RequestAnalyzer(Protocol):
    name: str

    def analyze(self, request: InferenceRequest) -> RequestAnalysis: ...


def _count(patterns: list[str], text: str) -> int:
    return sum(1 for p in patterns if re.search(p, text))


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


class HeuristicAnalyzer:
    name = "heuristic-v1"

    def analyze(self, request: InferenceRequest) -> RequestAnalysis:
        text = request.prompt
        low = text.lower()
        tokens = estimate_tokens(text)
        signals: list[str] = []

        scores: dict[str, float] = {}
        for task, pats in _KEYWORDS.items():
            s = sum(w for p, w in pats if re.search(p, low, flags=re.MULTILINE))
            if s:
                scores[task] = s
        # Code-like structure (braces, semicolons, indentation) is a strong coding signal.
        if re.search(r"[{};]\s*\n|\n {4}\S|=>|->|\(\)\s*:", text):
            scores["coding"] = scores.get("coding", 0) + 1.5
        # "Write a ... function/script/class" phrasing.
        if re.search(r"\b(write|create|build|implement)\b.{0,40}\b(function|script|class|program|endpoint|query)\b", low):
            scores["coding"] = scores.get("coding", 0) + 1.5

        if tokens >= LONG_CONTEXT_TOKENS:
            task_type = "long_context"
            signals.append(f"~{tokens} input tokens (long context)")
        elif scores:
            # QA is the weakest signal: only wins if nothing more specific is present.
            specific = {k: v for k, v in scores.items() if k != "question_answering"}
            best = max(specific, key=specific.get) if specific else None
            if best and specific[best] >= 1.0:
                task_type = best
            else:
                task_type = max(scores, key=scores.get)
            signals.append(f"task keywords → {task_type} (score {scores[task_type]:.1f})")
        else:
            task_type = "general"
            signals.append("no strong task keywords → general")

        # --- complexity ---------------------------------------------------------------------
        length_factor = clip01(math.log10(max(tokens, 1)) / 4.0) * 0.35  # 10 tok→0.09, 1k→0.26
        boosts = sum(b for p, b in _COMPLEXITY_BOOSTS if re.search(p, low))
        questions = max(0, low.count("?") - 1) * 0.04
        simple = _count(_SIMPLE_MARKERS, low) * 0.08
        complexity = clip01(_TASK_BASE_COMPLEXITY[task_type] + length_factor + boosts + questions - simple)
        if boosts:
            signals.append(f"complexity markers (+{boosts:.2f})")

        # --- reasoning / coding requirement ---------------------------------------------------
        reasoning_kw = scores.get("reasoning", 0.0)
        reasoning = clip01(_TASK_BASE_REASONING[task_type] + min(0.25, 0.05 * reasoning_kw) + 0.3 * complexity)
        coding_kw = scores.get("coding", 0.0)
        if task_type == "coding":
            coding = clip01(0.6 + 0.4 * complexity)
        else:
            coding = clip01(min(0.4, 0.08 * coding_kw))

        # --- quality / cost / latency sensitivity ---------------------------------------------
        quality = 0.45 + 0.5 * complexity + 0.06 * _count(_QUALITY_MARKERS, low)
        if task_type in ("coding", "reasoning", "data_analysis"):
            quality += 0.10
        if task_type == "classification":
            quality -= 0.05

        latency = 0.30 + 0.15 * _count(_LATENCY_MARKERS, low) + (0.15 if complexity < 0.25 else 0.0)
        cost = 0.40 + 0.15 * _count(_COST_MARKERS, low) + 0.2 * (1 - complexity)

        if request.max_latency_ms is not None:
            latency += 0.35 if request.max_latency_ms <= 1000 else 0.15
            signals.append(f"latency budget {request.max_latency_ms:.0f} ms")
        if request.max_cost is not None:
            cost += 0.25
            signals.append(f"cost budget ${request.max_cost:g}")
        if request.mode == RoutingMode.LOW_LATENCY:
            latency += 0.2
        elif request.mode == RoutingMode.LOW_COST:
            cost += 0.2
        elif request.mode == RoutingMode.HIGH_QUALITY:
            quality += 0.15

        base_out = _TASK_OUTPUT_TOKENS[task_type] or int(tokens * 1.1) + 20
        expected_out = int(base_out * (0.6 + 0.9 * complexity))

        return RequestAnalysis(
            task_type=task_type,
            complexity=round(complexity, 3),
            reasoning_requirement=round(reasoning, 3),
            coding_requirement=round(coding, 3),
            context_size=tokens,
            expected_output_tokens=max(8, expected_out),
            quality_requirement=round(clip01(quality), 3),
            cost_sensitivity=round(clip01(cost), 3),
            latency_sensitivity=round(clip01(latency), 3),
            signals=signals,
            analyzer=self.name,
        )
