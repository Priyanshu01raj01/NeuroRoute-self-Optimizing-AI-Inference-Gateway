import pytest

from app.chat.groq_client import ChatCompletion, ChatProviderError, GroqChatClient
from app.chat.intent import IntentDetector
from app.core.config import Settings
from app.core.schemas import ChatTurn

CASES = [
    # 1. general / simple → NeuroFast
    ("What is HTTP?", "NeuroFast"),
    ("What is the capital of Japan?", "NeuroFast"),
    ("hello", "NeuroFast"),
    # 2. detailed conceptual → NeuroBalanced
    ("Explain in detail how photosynthesis works", "NeuroBalanced"),
    ("Compare capitalism and socialism", "NeuroBalanced"),
    ("What are the pros and cons of remote work?", "NeuroBalanced"),
    # 3. programming → NeuroCode
    ("Explain React hooks", "NeuroCode"),
    ("Write a Python function that detects duplicate values in a list.", "NeuroCode"),
    ("Why does my code throw TypeError: undefined is not a function?", "NeuroCode"),
    ("Optimize this SQL query: SELECT * FROM users WHERE id IN (SELECT user_id FROM orders)", "NeuroCode"),
    # 4. complex reasoning → NeuroReason
    ("Prove that the square root of 2 is irrational", "NeuroReason"),
    ("Solve 3x + 7 = 22 step by step", "NeuroReason"),
    ("If a train leaves at 3pm going 60 km/h and another leaves at 4pm going 90 km/h, when does the second catch up?", "NeuroReason"),
    ("What is the probability of rolling two sixes with two dice?", "NeuroReason"),
]


@pytest.mark.parametrize("prompt,mode", CASES)
def test_intent_detection(prompt, mode):
    d = IntentDetector().detect(prompt)
    assert d.mode == mode, d.signals
    assert d.signals and 0 < d.confidence <= 1


def test_follow_up_keeps_previous_mode_but_new_topic_switches():
    h = [ChatTurn(role="user", content="Write a Python function to sort a list"),
         ChatTurn(role="assistant", content="def sort_list(xs): ...", mode="NeuroCode")]
    det = IntentDetector()
    assert det.detect("Can you make it faster?", h).mode == "NeuroCode"
    assert det.detect("Can you make it faster?", h).follow_up
    assert det.detect("What is the capital of Italy?", h).mode == "NeuroFast"


@pytest.fixture
def fake_groq(client, monkeypatch):
    st = client.app.state.neuro
    calls = []

    async def complete(mode, messages):
        calls.append((mode, messages))
        return ChatCompletion(text=f"**answer** from {mode}", model=st.groq.model_for(mode), latency_ms=42.0,
                              input_tokens=10, output_tokens=5)

    monkeypatch.setattr(type(st.groq), "configured", property(lambda self: True))
    monkeypatch.setattr(st.groq, "complete", complete)
    return calls


def test_chat_endpoint_routes_by_intent(client, fake_groq):
    r = client.post("/api/chat", json={"message": "Explain React hooks", "conversationHistory": []})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["mode"] == "NeuroCode" and d["detectedMode"] == "NeuroCode"
    assert d["answer"] == "**answer** from NeuroCode" and d["model"]
    assert d["routing"]["selected_model"] == "NeuroCode" and d["routing"]["response"] == d["answer"]
    assert d["routing"]["routing_reason"]["reasons"][0].startswith("Intent: programming")
    mode, msgs = fake_groq[0]
    assert mode == "NeuroCode" and msgs[0]["role"] == "system" and msgs[-1] == {"role": "user", "content": "Explain React hooks"}
    # telemetry is recorded like any other live request
    assert client.get("/api/v1/routing/history").json()["items"][0]["selected_model"] == "NeuroCode"


def test_chat_sends_conversation_history(client, fake_groq):
    hist = [{"role": "user", "content": "Write a Python function to sort a list"},
            {"role": "assistant", "content": "def sort_list(xs): return sorted(xs)", "mode": "NeuroCode"}]
    d = client.post("/api/chat", json={"message": "Now add type hints", "conversationHistory": hist}).json()
    assert d["mode"] == "NeuroCode" and d["intent"]["follow_up"]
    _, msgs = fake_groq[-1]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[2]["content"].startswith("def sort_list")


def test_chat_falls_back_when_mode_is_down(client, fake_groq):
    client.post("/api/v1/models/NeuroCode/failure", json={"mode": "outage"})
    d = client.post("/api/chat", json={"message": "Write a Python function that reverses a string"}).json()
    assert d["detectedMode"] == "NeuroCode" and d["mode"] != "NeuroCode"
    assert d["routing"]["fallback_used"]


def test_chat_validation_and_missing_key(client, monkeypatch):
    monkeypatch.setattr(type(client.app.state.neuro.groq), "configured", property(lambda self: False))
    assert client.post("/api/chat", json={"message": "   "}).status_code == 422
    assert client.post("/api/chat", json={"message": "hi", "conversationHistory": [{"role": "system", "content": "x"}]}).status_code == 422
    r = client.post("/api/chat", json={"message": "What is HTTP?"})
    assert r.status_code == 503 and "GROQ_API_KEY" in r.json()["detail"] and r.json()["mode"] == "NeuroFast"


def test_provider_error_is_reported(client, monkeypatch):
    st = client.app.state.neuro
    monkeypatch.setattr(type(st.groq), "configured", property(lambda self: True))

    async def boom(mode, messages):
        raise ChatProviderError("Groq rate limit reached. Wait a moment and try again.", 429)

    monkeypatch.setattr(st.groq, "complete", boom)
    r = client.post("/api/chat", json={"message": "What is HTTP?"})
    assert r.status_code == 429 and "rate limit" in r.json()["detail"]


def test_groq_key_settings():
    assert not GroqChatClient(Settings(_env_file=None, groq_api_key=None)).configured
    assert not GroqChatClient(Settings(_env_file=None, groq_api_key="your_groq_api_key_here")).configured
    c = GroqChatClient(Settings(_env_file=None, groq_api_key="gsk_test"))
    assert c.configured and c.model_for("NeuroReason") and "gsk_test" not in repr(c.s)
