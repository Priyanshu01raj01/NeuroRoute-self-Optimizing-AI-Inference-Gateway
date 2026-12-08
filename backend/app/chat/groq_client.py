"""Groq chat client for the Playground chatbot (official `groq` SDK).

Each application mode maps to a configurable Groq model plus generation settings. The API key
comes only from the backend environment (GROQ_API_KEY) and is never returned to the frontend.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings

_PLACEHOLDER_KEYS = {"", "your_groq_api_key_here", "changeme"}

_BASE_SYSTEM = (
    "You are NeuroRoute, a helpful AI assistant inside an inference gateway's Playground. "
    "Answer the user's latest message using the conversation so far as context. "
    "Format answers in Markdown; put code in fenced code blocks with a language tag."
)
_MODE_SYSTEM = {
    "NeuroFast": "Mode: NeuroFast. Give a short, direct, accurate answer. Skip preamble; a few sentences at most unless asked for more.",
    "NeuroBalanced": "Mode: NeuroBalanced. Give a clear, well-structured explanation with useful detail, examples and comparisons where helpful. Use headings or lists when they aid reading.",
    "NeuroCode": "Mode: NeuroCode. You are an expert software engineer. Give correct, idiomatic, runnable code in fenced blocks, explain key decisions briefly, point out bugs and edge cases, and suggest tests when relevant.",
    "NeuroReason": "Mode: NeuroReason. Work through the problem carefully and logically. Show the key steps of the reasoning or calculation, check the result, and finish with a clearly marked final answer.",
}
_TEMPERATURE = {"NeuroFast": 0.4, "NeuroBalanced": 0.6, "NeuroCode": 0.2, "NeuroReason": 0.3}


class ChatProviderError(Exception):
    """A Groq call failed. `status` is the HTTP status the API should return."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


@dataclass
class ChatCompletion:
    text: str
    model: str
    latency_ms: float
    input_tokens: int
    output_tokens: int


class GroqChatClient:
    def __init__(self, settings: Settings):
        self.s = settings
        self._client: Any = None

    @property
    def configured(self) -> bool:
        key = (self.s.groq_api_key or "").strip()
        return key.lower() not in _PLACEHOLDER_KEYS

    def model_for(self, mode: str) -> str:
        return {
            "NeuroFast": self.s.groq_model_fast,
            "NeuroBalanced": self.s.groq_model_balanced,
            "NeuroCode": self.s.groq_model_code,
            "NeuroReason": self.s.groq_model_reason,
        }.get(mode, self.s.groq_model_balanced)

    def _effort_for(self, mode: str) -> str:
        return {
            "NeuroFast": self.s.groq_effort_fast,
            "NeuroBalanced": self.s.groq_effort_balanced,
            "NeuroCode": self.s.groq_effort_code,
            "NeuroReason": self.s.groq_effort_reason,
        }.get(mode, "medium")

    def _get_client(self):
        if self._client is None:
            from groq import AsyncGroq  # imported lazily so the gateway runs without the SDK configured

            kw: dict[str, Any] = {"api_key": self.s.groq_api_key.strip(), "timeout": self.s.groq_timeout_s, "max_retries": 1}
            if self.s.groq_base_url:
                kw["base_url"] = self.s.groq_base_url
            self._client = AsyncGroq(**kw)
        return self._client

    def build_messages(self, mode: str, history: list[dict[str, str]], message: str) -> list[dict[str, str]]:
        system = f"{_BASE_SYSTEM}\n\n{_MODE_SYSTEM.get(mode, _MODE_SYSTEM['NeuroBalanced'])}"
        return [{"role": "system", "content": system}, *history, {"role": "user", "content": message}]

    async def complete(self, mode: str, messages: list[dict[str, str]]) -> ChatCompletion:
        if not self.configured:
            raise ChatProviderError(
                "Groq API key is not configured. Add GROQ_API_KEY to the backend .env file and restart the backend.", 503)
        import groq

        model = self.model_for(mode)
        params: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": _TEMPERATURE.get(mode, 0.5),
            "max_completion_tokens": self.s.groq_max_tokens,
        }
        effort = self._effort_for(mode)
        if "gpt-oss" in model and effort:
            params["reasoning_effort"] = effort
            params["include_reasoning"] = False  # return only the final answer
        start = time.perf_counter()
        try:
            resp = await self._get_client().chat.completions.create(**params)
        except groq.AuthenticationError as e:
            raise ChatProviderError("Groq rejected the API key. Check GROQ_API_KEY in the backend .env file.", 502) from e
        except groq.PermissionDeniedError as e:
            raise ChatProviderError("This Groq API key is not allowed to use the configured model.", 502) from e
        except groq.NotFoundError as e:
            raise ChatProviderError(f"Groq model '{model}' was not found. Update the model setting for {mode}.", 502) from e
        except groq.RateLimitError as e:
            raise ChatProviderError("Groq rate limit reached. Wait a moment and try again.", 429) from e
        except groq.APITimeoutError as e:
            raise ChatProviderError("Groq took too long to respond. Please try again.", 504) from e
        except groq.APIConnectionError as e:
            raise ChatProviderError("Could not connect to Groq. Check the backend's internet connection.", 502) from e
        except groq.BadRequestError as e:
            raise ChatProviderError(f"Groq could not process this request: {_detail(e)}", 422) from e
        except groq.APIStatusError as e:
            raise ChatProviderError(f"Groq returned an error ({e.status_code}). Please try again.", 502) from e
        latency = (time.perf_counter() - start) * 1000

        choice = resp.choices[0] if resp.choices else None
        text = (choice.message.content or "").strip() if choice else ""
        if not text:
            raise ChatProviderError("Groq returned an empty answer. Please try again.", 502)
        usage = getattr(resp, "usage", None)
        return ChatCompletion(
            text=text,
            model=getattr(resp, "model", None) or model,
            latency_ms=latency,
            input_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            output_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
        )


def _detail(e: Exception) -> str:
    body = getattr(e, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and isinstance(err.get("message"), str):
            return err["message"][:300]
    return "bad request"
