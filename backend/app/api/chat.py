"""Playground chatbot: POST /api/chat.

message → intent detection (NeuroFast / NeuroBalanced / NeuroCode / NeuroReason) → the existing
routing engine (same analysis, candidate scores, health checks, fallback and telemetry as
/api/v1/inference, with the detected mode as the preferred model) → Groq generates the answer
with the model configured for the mode that served the request.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.api.routes import state
from app.chat.groq_client import ChatProviderError
from app.core.schemas import ChatRequest, ChatResponse, ChatTurn, InferenceRequest

router = APIRouter(prefix="/api")

_HISTORY_CHAR_BUDGET = 48_000


def _error(status: int, detail: str, **extra) -> JSONResponse:
    return JSONResponse({"error": "chat_error", "detail": detail, **extra}, status_code=status)


def trim_history(history: list[ChatTurn], max_messages: int) -> list[dict[str, str]]:
    """Most recent turns that fit the message and character budgets, oldest first."""
    out: list[dict[str, str]] = []
    used = 0
    for t in reversed(history[-max_messages:] if max_messages > 0 else []):
        if used + len(t.content) > _HISTORY_CHAR_BUDGET:
            break
        out.append({"role": t.role, "content": t.content})
        used += len(t.content)
    out.reverse()
    while out and out[0]["role"] == "assistant":  # start the context on a user turn
        out.pop(0)
    return out


@router.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request):
    st = state(request)
    if len(body.message) > st.settings.max_prompt_chars:
        return _error(422, f"message exceeds {st.settings.max_prompt_chars} characters")

    decision = st.intent.detect(body.message, body.conversationHistory)
    if not st.groq.configured:
        return _error(503, "Groq API key is not configured. Add GROQ_API_KEY to the backend .env file and restart the backend.",
                      mode=decision.mode)

    # Route through the existing gateway in virtual time: no simulated sleep, real health/fallback rules.
    preferred = decision.mode if decision.mode in st.registry else None
    outcome = await st.engine.route(
        InferenceRequest(prompt=body.message, mode=body.routingMode, max_latency_ms=body.maxLatencyMs, max_cost=body.maxCost,
                         allow_exploration=False, preferred_model=preferred),
        time_scale=0.0, source="live",
    )
    routed = outcome.response
    if not routed.success:
        st.store.add_records([outcome.record])
        st.persist_learning()
        return _error(503, "Every NeuroRoute mode is unavailable right now (see Failure simulation). Restore a model and try again.",
                      mode=decision.mode)
    served = routed.selected_model  # equals decision.mode unless that mode was down and the router fell back

    history = trim_history(body.conversationHistory, st.settings.chat_history_messages)
    try:
        result = await st.groq.complete(served, st.groq.build_messages(served, history, body.message))
    except ChatProviderError as e:
        return _error(e.status, str(e), mode=served)

    # Reflect the real answer and intent decision in the existing routing explanation.
    exp = routed.routing_reason
    exp.reasons.insert(0, f"Intent: {decision.intent} → {decision.mode} (confidence {decision.confidence:.2f})")
    if served != decision.mode:
        exp.reasons.insert(1, f"{decision.mode} is unavailable, so the router served this request with {served}")
    exp.analysis.signals.insert(0, f"intent → {decision.mode}")
    routed.response = result.text
    routed.latency_ms = round(result.latency_ms, 1)
    for a in exp.attempts:
        if a.model_id == served and a.success:
            a.latency_ms = routed.latency_ms
    record = outcome.record
    record["latency_ms"] = routed.latency_ms
    record["explanation"] = exp.model_dump()
    st.store.add_records([record])
    st.persist_learning()

    return ChatResponse(mode=served, answer=result.text, detectedMode=decision.mode, intent=decision, model=result.model,
                        latencyMs=routed.latency_ms, routing=routed)
