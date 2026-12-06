"""Persistence layer (SQLAlchemy). SQLite by default; set NEUROROUTE_DATABASE_URL to a
PostgreSQL URL to switch. All DB access goes through `TelemetryStore`."""
from __future__ import annotations

import time
from typing import Any, Iterable

from sqlalchemy import JSON, Boolean, Float, Integer, String, create_engine, delete, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


class InferenceRecord(Base):
    __tablename__ = "inference_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    created_at: Mapped[float] = mapped_column(Float, index=True)
    source: Mapped[str] = mapped_column(String(20), index=True)  # live | simulation
    simulation_id: Mapped[str | None] = mapped_column(String(40), index=True, nullable=True)
    prompt: Mapped[str] = mapped_column(String(500))
    task_type: Mapped[str] = mapped_column(String(32), index=True)
    complexity: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(String(20))
    selected_model: Mapped[str] = mapped_column(String(64), index=True)
    initial_model: Mapped[str] = mapped_column(String(64))
    score: Mapped[float] = mapped_column(Float)
    exploration: Mapped[bool] = mapped_column(Boolean, default=False)
    latency_ms: Mapped[float] = mapped_column(Float)
    estimated_cost: Mapped[float] = mapped_column(Float)
    actual_cost: Mapped[float] = mapped_column(Float)
    baseline_cost: Mapped[float] = mapped_column(Float)
    success: Mapped[bool] = mapped_column(Boolean)
    quality: Mapped[float | None] = mapped_column(Float, nullable=True)
    fallback_used: Mapped[bool] = mapped_column(Boolean)
    attempts: Mapped[int] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    explanation: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class ModelStateRow(Base):
    __tablename__ = "model_state"
    model_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)  # registration payload (no secrets)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    failure_mode: Mapped[str] = mapped_column(String(20), default="none")
    updated_at: Mapped[float] = mapped_column(Float)


class KeyValueRow(Base):
    """Optimizer state, health state and other singletons."""

    __tablename__ = "kv_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[float] = mapped_column(Float)


class SimulationResultRow(Base):
    __tablename__ = "simulation_results"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # simulation | benchmark
    created_at: Mapped[float] = mapped_column(Float, index=True)
    params: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)


_RECORD_COLS = [c.name for c in InferenceRecord.__table__.columns if c.name != "id"]


def _row_to_dict(r: InferenceRecord, with_explanation: bool = False) -> dict[str, Any]:
    d = {c: getattr(r, c) for c in _RECORD_COLS if c != "explanation"}
    if with_explanation:
        d["explanation"] = r.explanation
    return d


class TelemetryStore:
    def __init__(self, url: str):
        kwargs: dict[str, Any] = {}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if url in ("sqlite://", "sqlite:///:memory:"):
                kwargs["poolclass"] = StaticPool
        self.engine = create_engine(url, future=True, **kwargs)
        self.Session = sessionmaker(self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)

    # --- inference records --------------------------------------------------------------------
    def add_records(self, records: Iterable[dict[str, Any]], simulation_id: str | None = None) -> None:
        rows = []
        for r in records:
            data = {k: r.get(k) for k in _RECORD_COLS}
            data["simulation_id"] = simulation_id or r.get("simulation_id")
            if data.get("error"):
                data["error"] = str(data["error"])[:300]
            rows.append(InferenceRecord(**data))
        with self.Session.begin() as s:
            s.add_all(rows)

    def recent_records(self, limit: int = 50, source: str | None = None, with_explanation: bool = False) -> list[dict]:
        with self.Session() as s:
            q = select(InferenceRecord).order_by(InferenceRecord.id.desc()).limit(limit)
            if source:
                q = q.where(InferenceRecord.source == source)
            return [_row_to_dict(r, with_explanation) for r in s.scalars(q)]

    def all_records(self, source: str | None = None, since: float | None = None, limit: int = 100_000) -> list[dict]:
        with self.Session() as s:
            q = select(InferenceRecord).order_by(InferenceRecord.id.asc())
            if source:
                q = q.where(InferenceRecord.source == source)
            if since:
                q = q.where(InferenceRecord.created_at >= since)
            q = q.limit(limit)
            return [_row_to_dict(r) for r in s.scalars(q)]

    def get_record(self, request_id: str) -> dict | None:
        with self.Session() as s:
            r = s.scalar(select(InferenceRecord).where(InferenceRecord.request_id == request_id))
            return _row_to_dict(r, True) if r else None

    def count_records(self) -> int:
        with self.Session() as s:
            return s.scalar(select(func.count(InferenceRecord.id))) or 0

    # --- model state --------------------------------------------------------------------------
    def save_model(self, model_id: str, payload: dict, builtin: bool, enabled: bool, failure_mode: str) -> None:
        with self.Session.begin() as s:
            row = s.get(ModelStateRow, model_id)
            if row is None:
                s.add(ModelStateRow(model_id=model_id, payload=payload, builtin=builtin, enabled=enabled,
                                    failure_mode=failure_mode, updated_at=time.time()))
            else:
                row.payload, row.builtin, row.enabled, row.failure_mode, row.updated_at = payload, builtin, enabled, failure_mode, time.time()

    def load_models(self) -> list[dict]:
        with self.Session() as s:
            return [{"model_id": r.model_id, "payload": r.payload, "builtin": r.builtin, "enabled": r.enabled,
                     "failure_mode": r.failure_mode} for r in s.scalars(select(ModelStateRow))]

    def delete_model(self, model_id: str) -> None:
        with self.Session.begin() as s:
            s.execute(delete(ModelStateRow).where(ModelStateRow.model_id == model_id))

    # --- key/value ----------------------------------------------------------------------------
    def put_kv(self, key: str, value: dict) -> None:
        with self.Session.begin() as s:
            row = s.get(KeyValueRow, key)
            if row is None:
                s.add(KeyValueRow(key=key, value=value, updated_at=time.time()))
            else:
                row.value, row.updated_at = value, time.time()

    def get_kv(self, key: str) -> dict | None:
        with self.Session() as s:
            row = s.get(KeyValueRow, key)
            return row.value if row else None

    # --- simulation results -------------------------------------------------------------------
    def save_simulation(self, sim_id: str, kind: str, params: dict, summary: dict) -> None:
        with self.Session.begin() as s:
            s.add(SimulationResultRow(id=sim_id, kind=kind, created_at=time.time(), params=params, summary=summary))

    def list_simulations(self, limit: int = 20, kind: str | None = None) -> list[dict]:
        with self.Session() as s:
            q = select(SimulationResultRow).order_by(SimulationResultRow.created_at.desc()).limit(limit)
            if kind:
                q = q.where(SimulationResultRow.kind == kind)
            return [{"id": r.id, "kind": r.kind, "created_at": r.created_at, "params": r.params, "summary": r.summary}
                    for r in s.scalars(q)]

    # --- maintenance --------------------------------------------------------------------------
    def reset_telemetry(self) -> None:
        with self.Session.begin() as s:
            s.execute(delete(InferenceRecord))
            s.execute(delete(SimulationResultRow))
            s.execute(delete(KeyValueRow))
