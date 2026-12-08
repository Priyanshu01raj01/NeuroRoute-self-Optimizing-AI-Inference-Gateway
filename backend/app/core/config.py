"""Application configuration, loaded from environment variables (prefix NEUROROUTE_)."""
from __future__ import annotations

from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # .env is read from the repo root and from backend/ (the backend/ file wins when both exist).
    model_config = SettingsConfigDict(env_prefix="NEUROROUTE_", env_file=("../.env", ".env"), extra="ignore", populate_by_name=True)

    app_name: str = "NeuroRoute"
    environment: str = "development"

    # Persistence (any SQLAlchemy URL; SQLite by default, PostgreSQL later)
    database_url: str = "sqlite:///./neuroroute.db"

    # Security
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"
    rate_limit_per_minute: int = 240
    max_body_bytes: int = 64_000
    max_prompt_chars: int = 20_000

    # Live simulated adapters actually sleep for their simulated latency (x this factor).
    live_time_scale: float = 1.0

    # Reliability
    default_timeout_ms: int = 4_000
    max_retries: int = 1  # retries on the same model for transient errors
    max_fallbacks: int = 2  # additional candidate models tried after the primary
    breaker_failure_threshold: int = 3  # consecutive failures that open the circuit
    breaker_error_rate: float = 0.5  # error rate over the window that opens the circuit
    breaker_window: int = 12
    breaker_cooldown_s: float = 15.0
    health_window_s: float = 120.0  # outcomes older than this no longer affect the health score

    # Adaptive optimization
    exploration_epsilon_live: float = 0.03
    exploration_epsilon_start: float = 0.20
    exploration_epsilon_min: float = 0.03
    exploration_decay_obs: float = 250.0  # e-folding number of observations
    exploration_margin: float = 0.25  # explore only among models within this score of the best
    uncertainty_bonus: float = 0.06  # max optimism bonus for untried (model, task) pairs
    prior_strength: float = 8.0  # pseudo-observations behind the advertised prior
    ewma_alpha: float = 0.08

    # Cost-saved baseline: what a "send everything to the premium model" setup would cost.
    baseline_model: str = "NeuroReason"

    # Optional real providers (never sent to the frontend)
    openai_api_key: str | None = Field(default=None, repr=False)
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str | None = Field(default=None, repr=False)
    anthropic_model: str = "claude-haiku-5-5"
    ollama_base_url: str | None = None
    ollama_model: str = "llama3.1"

    # Groq chatbot (Playground /api/chat). The key is read from GROQ_API_KEY and never sent to the frontend.
    groq_api_key: str | None = Field(default=None, repr=False,
                                     validation_alias=AliasChoices("GROQ_API_KEY", "NEUROROUTE_GROQ_API_KEY"))
    groq_base_url: str | None = None  # leave empty for the official endpoint
    groq_timeout_s: float = 60.0
    # Groq model behind each application mode. These are Groq model IDs; NeuroFast etc. are NeuroRoute modes.
    groq_model_fast: str = "openai/gpt-oss-20b"
    groq_model_balanced: str = "openai/gpt-oss-120b"
    groq_model_code: str = "openai/gpt-oss-120b"
    groq_model_reason: str = "openai/gpt-oss-120b"
    # Reasoning effort per mode (low | medium | high). Only sent to models that support it (gpt-oss family).
    groq_effort_fast: str = "low"
    groq_effort_balanced: str = "medium"
    groq_effort_code: str = "medium"
    groq_effort_reason: str = "high"
    groq_max_tokens: int = 4096
    chat_history_messages: int = 20  # most recent conversation turns sent to Groq as context

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
