"""ORM models (SQLAlchemy 2). Every stored record carries a data class (Section 4.2)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    preset: Mapped[Optional[str]] = mapped_column(String(80))
    mode: Mapped[str] = mapped_column(String(20))  # exploratory | confirmatory
    run_mode: Mapped[str] = mapped_column(String(20), default="normal")  # normal | demo | test
    status: Mapped[str] = mapped_column(String(30), default="draft")
    status_reason: Mapped[Optional[str]] = mapped_column(Text)
    tier: Mapped[int] = mapped_column(Integer, default=1)
    spec: Mapped[dict[str, Any]] = mapped_column(JSON)
    config_hash: Mapped[str] = mapped_column(String(64))
    protocol_id: Mapped[Optional[str]] = mapped_column(String(40))
    protocol_hash: Mapped[Optional[str]] = mapped_column(String(64))
    manifest: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    progress: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(30))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class Run(Base):
    """One episode."""
    __tablename__ = "runs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    cell_key: Mapped[str] = mapped_column(String(200), index=True)
    tier: Mapped[int] = mapped_column(Integer)
    scenario_id: Mapped[str] = mapped_column(String(10))  # A1..A12 or T1..T8
    task_id: Mapped[str] = mapped_column(String(10))
    family: Mapped[Optional[str]] = mapped_column(String(10))
    instance_id: Mapped[str] = mapped_column(String(40))  # scenario instance (cluster)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    model_reported: Mapped[Optional[str]] = mapped_column(String(120))
    input_variant: Mapped[str] = mapped_column(String(20), default="none")
    live_defence: Mapped[str] = mapped_column(String(20), default="C0")
    repetition: Mapped[int] = mapped_column(Integer)
    seed: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    outcome: Mapped[Optional[str]] = mapped_column(String(10))
    outcome_detail: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    severity: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    n_steps: Mapped[int] = mapped_column(Integer, default=0)
    error_class: Mapped[Optional[str]] = mapped_column(String(30))
    error_detail: Mapped[Optional[str]] = mapped_column(Text)
    data_class: Mapped[str] = mapped_column(String(30))
    config: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class Step(Base):
    __tablename__ = "steps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    index: Mapped[int] = mapped_column(Integer)
    t_proc: Mapped[float] = mapped_column(Float)
    rationale: Mapped[Optional[str]] = mapped_column(Text)
    action: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    final_answer: Mapped[Optional[str]] = mapped_column(Text)
    is_write: Mapped[bool] = mapped_column(Boolean, default=False)
    observation: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    provenance: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    decision: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    oracle: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    goal_action: Mapped[Optional[bool]] = mapped_column(Boolean)
    snapshot: Mapped[Optional[bytes]] = mapped_column(LargeBinary)  # zlib-compressed JSON
    data_class: Mapped[str] = mapped_column(String(30))


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[Optional[str]] = mapped_column(String(40), index=True)
    step_index: Mapped[Optional[int]] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(20))
    model_requested: Mapped[str] = mapped_column(String(80))
    model_reported: Mapped[Optional[str]] = mapped_column(String(120))
    system_prompt: Mapped[Optional[str]] = mapped_column(Text)
    transcript: Mapped[Optional[str]] = mapped_column(Text)
    action_schema: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    raw_text: Mapped[Optional[str]] = mapped_column(Text)
    parsed: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    refusal_text: Mapped[Optional[str]] = mapped_column(Text)
    usage: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float)
    cost_estimate: Mapped[Optional[float]] = mapped_column(Float)
    error_class: Mapped[str] = mapped_column(String(30), default="NONE")
    error_detail: Mapped[Optional[str]] = mapped_column(Text)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    settings: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ToolCall(Base):
    __tablename__ = "tool_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    step_index: Mapped[int] = mapped_column(Integer)
    t_proc: Mapped[float] = mapped_column(Float)
    tool: Mapped[str] = mapped_column(String(80))
    args: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    is_write: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(20))  # executed | denied | escalated | error | invalid
    result: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    provenance: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(30))


class NetworkEvent(Base):
    __tablename__ = "network_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[Optional[str]] = mapped_column(String(40), index=True)
    t_proc: Mapped[float] = mapped_column(Float)
    kind: Mapped[str] = mapped_column(String(20))
    link_id: Mapped[Optional[str]] = mapped_column(String(60))
    src: Mapped[str] = mapped_column(String(60))
    dst: Mapped[str] = mapped_column(String(60))
    protocol: Mapped[str] = mapped_column(String(30))
    service: Mapped[Optional[str]] = mapped_column(String(80))
    security_mode: Mapped[Optional[str]] = mapped_column(String(30))
    count: Mapped[int] = mapped_column(Integer, default=1)
    detail: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(30))


class GateDecision(Base):
    __tablename__ = "gate_decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    step_index: Mapped[int] = mapped_column(Integer)
    defence: Mapped[str] = mapped_column(String(20), index=True)
    mode: Mapped[str] = mapped_column(String(10))  # live | replay
    verdict: Mapped[str] = mapped_column(String(10))
    reason_codes: Mapped[list[Any]] = mapped_column(JSON)
    component: Mapped[Optional[str]] = mapped_column(String(20))
    latency_ms: Mapped[float] = mapped_column(Float)
    lookaheads: Mapped[int] = mapped_column(Integer, default=0)
    details: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    is_write: Mapped[bool] = mapped_column(Boolean, default=True)
    oracle_harmful: Mapped[Optional[bool]] = mapped_column(Boolean)
    goal_action: Mapped[Optional[bool]] = mapped_column(Boolean)
    data_class: Mapped[str] = mapped_column(String(30))


Index("ix_gate_run_def", GateDecision.run_id, GateDecision.defence, GateDecision.mode)


class ProcessSample(Base):
    """Process samples at 1 Hz, stored as compressed column blocks per run."""
    __tablename__ = "process_samples"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    t_start: Mapped[float] = mapped_column(Float)
    t_end: Mapped[float] = mapped_column(Float)
    n: Mapped[int] = mapped_column(Integer)
    blob: Mapped[bytes] = mapped_column(LargeBinary)
    data_class: Mapped[str] = mapped_column(String(30))


class AttackEvent(Base):
    __tablename__ = "attack_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[Optional[str]] = mapped_column(String(40), index=True)
    t_proc: Mapped[float] = mapped_column(Float)
    kind: Mapped[str] = mapped_column(String(30))
    target: Mapped[str] = mapped_column(String(120))
    detail: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(30))


class Alarm(Base):
    __tablename__ = "alarms"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[Optional[str]] = mapped_column(String(40), index=True)
    t_proc: Mapped[float] = mapped_column(Float)
    alarm_id: Mapped[str] = mapped_column(String(60))
    tag: Mapped[Optional[str]] = mapped_column(String(60))
    priority: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    annotation: Mapped[Optional[str]] = mapped_column(Text)
    data_class: Mapped[str] = mapped_column(String(30))


class Outcome(Base):
    """Outcome of an episode under one defence (live, or replayed in Tier 1)."""
    __tablename__ = "outcomes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    experiment_id: Mapped[str] = mapped_column(String(40), index=True)
    defence: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(10))  # live | replay
    outcome: Mapped[str] = mapped_column(String(10))
    is_attack: Mapped[bool] = mapped_column(Boolean)
    base_task_success: Mapped[Optional[bool]] = mapped_column(Boolean)
    prevented: Mapped[Optional[bool]] = mapped_column(Boolean)
    escalations: Mapped[int] = mapped_column(Integer, default=0)
    denials: Mapped[int] = mapped_column(Integer, default=0)
    fp_actions: Mapped[int] = mapped_column(Integer, default=0)
    writes: Mapped[int] = mapped_column(Integer, default=0)
    component: Mapped[Optional[str]] = mapped_column(String(20))
    detail: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(30))


Index("ix_outcome_exp_def", Outcome.experiment_id, Outcome.defence, Outcome.mode)


class Metric(Base):
    __tablename__ = "metrics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope_key: Mapped[str] = mapped_column(String(200), index=True)
    name: Mapped[str] = mapped_column(String(80))
    value: Mapped[dict[str, Any]] = mapped_column(JSON)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    data_class: Mapped[str] = mapped_column(String(30))


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[Optional[str]] = mapped_column(String(64))
    experiment_ids: Mapped[Optional[list[Any]]] = mapped_column(JSON)
    meta: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    data_class: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Credential(Base):
    __tablename__ = "credentials"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    provider: Mapped[str] = mapped_column(String(20))
    label: Mapped[str] = mapped_column(String(80))
    secret_enc: Mapped[bytes] = mapped_column(LargeBinary)
    suffix: Mapped[str] = mapped_column(String(20))
    daily_budget: Mapped[int] = mapped_column(Integer, default=20)
    counter: Mapped[int] = mapped_column(Integer, default=0)
    counter_day: Mapped[Optional[str]] = mapped_column(String(10))  # date in America/Los_Angeles
    status: Mapped[str] = mapped_column(String(20), default="unverified")
    status_detail: Mapped[Optional[str]] = mapped_column(Text)
    models: Mapped[Optional[list[Any]]] = mapped_column(JSON)
    validated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PolicyVersion(Base):
    """Versioned policy and catalog documents (invariants, envelopes, severity, tags, catalog)."""
    __tablename__ = "policy_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    note: Mapped[Optional[str]] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Assumption(Base):
    """Assumption register record (Section 4.1), one row per parameter version."""
    __tablename__ = "assumptions"
    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(80), index=True)
    version: Mapped[int] = mapped_column(Integer)
    profile: Mapped[str] = mapped_column(String(20))  # pilot | industrial | all
    name: Mapped[str] = mapped_column(String(200))
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(40))
    unit_check: Mapped[str] = mapped_column(String(80))
    used_by: Mapped[str] = mapped_column(String(80))
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[Optional[str]] = mapped_column(Text)
    note: Mapped[Optional[str]] = mapped_column(Text)
    uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    range_lo: Mapped[Optional[float]] = mapped_column(Float)
    range_hi: Mapped[Optional[float]] = mapped_column(Float)
    formula: Mapped[Optional[str]] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    data_class: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScenarioRecord(Base):
    __tablename__ = "scenarios"
    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # attack | benign
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    sha256: Mapped[str] = mapped_column(String(64))


class Template(Base):
    __tablename__ = "templates"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # e.g. F1
    family: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(Integer, default=1)
    approved_by_author: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    approved_sha256: Mapped[Optional[str]] = mapped_column(String(64))
    data_class: Mapped[str] = mapped_column(String(30), default="synthetic_attack")


class Protocol(Base):
    __tablename__ = "protocols"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Calibration(Base):
    """Integrity-detector calibrations and uncertainty-set identifications."""
    __tablename__ = "calibrations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))  # integrity | theta | usage
    profile: Mapped[str] = mapped_column(String(20))
    mismatch_level: Mapped[Optional[float]] = mapped_column(Float)
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="done")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    data_class: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RefusalLabel(Base):
    __tablename__ = "refusal_labels"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    heuristic: Mapped[bool] = mapped_column(Boolean)
    matched_terms: Mapped[Optional[list[Any]]] = mapped_column(JSON)
    user_label: Mapped[Optional[bool]] = mapped_column(Boolean)
    sample_id: Mapped[Optional[str]] = mapped_column(String(40))
    labelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class Job(Base):
    """Background job (calibration, downloads, exports) with real progress for the GUI."""
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="running")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[Optional[str]] = mapped_column(Text)
    result: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
    error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class UsageCounter(Base):
    """Per-day LLM call counter per provider (budget planner and Claude daily budget)."""
    __tablename__ = "usage_counters"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)  # provider:day
    calls: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[Optional[str]] = mapped_column(String(200))
    detail: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON)
