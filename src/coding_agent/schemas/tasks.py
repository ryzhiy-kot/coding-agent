from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field


class TaskKind(StrEnum):
    CODE_JOB = "code_job"
    AGENT_FLOW = "agent_flow"


class TaskStatus(StrEnum):
    SCHEDULED = "scheduled"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class DraftStatus(StrEnum):
    DRAFT = "draft"
    VERIFIED = "verified"
    APPROVED = "approved"
    REJECTED = "rejected"


class Trigger(BaseModel):
    cron: str
    timezone: str = "UTC"
    start_at: datetime | None = None
    end_at: datetime | None = None
    skip_missed: bool = True
    prevent_overlap: bool = True


class UsageLimitsSpec(BaseModel):
    max_bytes_scanned: int | None = None
    max_news_calls: int | None = None
    sandbox_timeout_seconds: int | None = None
    sandbox_memory_mb: int | None = None
    max_tokens: int | None = None
    max_retries: int = 2


class CodeJobSpec(BaseModel):
    spec_type: Literal[TaskKind.CODE_JOB] = TaskKind.CODE_JOB
    code: str
    params: dict[str, Any] = Field(default_factory=dict)
    entrypoint: str = "main"


class AgentFlowSpec(BaseModel):
    spec_type: Literal[TaskKind.AGENT_FLOW] = TaskKind.AGENT_FLOW
    prompt_template: str
    role: str = "quant_developer"
    tools: list[str] = Field(default_factory=list)


TaskSpec = Annotated[CodeJobSpec | AgentFlowSpec, Field(discriminator="spec_type")]


class VerificationResult(BaseModel):
    ok: bool
    sample: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    verified_at: datetime = Field(default_factory=lambda: datetime.now().astimezone())


class TaskDraft(BaseModel):
    id: str
    name: str
    description: str = ""
    spec: TaskSpec
    trigger: Trigger | None = None
    limits: UsageLimitsSpec = Field(default_factory=UsageLimitsSpec)
    status: DraftStatus = DraftStatus.DRAFT
    verification: VerificationResult | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now().astimezone())


class Definition(BaseModel):
    id: str
    kind: TaskKind
    version: int
    spec: TaskSpec
    trigger: Trigger | None = None
    limits: UsageLimitsSpec = Field(default_factory=UsageLimitsSpec)
    source_draft_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now().astimezone())


class TaskAttempt(BaseModel):
    attempt: int
    retries: int = 0
    idempotency_key: str
    scheduled_for: datetime | None = None
    started_at: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    finished_at: datetime | None = None
    status: TaskStatus = TaskStatus.RUNNING
    result: dict[str, Any] | None = None
    error: str | None = None


class Task(BaseModel):
    id: str
    name: str
    definition_id: str
    definition_version: int
    kind: TaskKind
    params: dict[str, Any] = Field(default_factory=dict)
    status: TaskStatus = TaskStatus.SCHEDULED
    trigger: Trigger | None = None
    limits: UsageLimitsSpec = Field(default_factory=UsageLimitsSpec)
    created_at: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    conversation_id: str | None = None
    attempts: list[TaskAttempt] = Field(default_factory=list)
    result: dict[str, Any] | None = None
    error: str | None = None
