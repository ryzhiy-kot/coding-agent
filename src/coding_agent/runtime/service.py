import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic_ai import Agent, UsageLimits
from pydantic_ai.conversation import Conversation
from pydantic_ai.exceptions import AgentRunError

from ..config.settings import get_config
from ..schemas.tasks import (
    CodeJobSpec,
    Definition,
    DraftStatus,
    Task,
    TaskAttempt,
    TaskDraft,
    TaskKind,
    TaskSpec,
    TaskStatus,
    Trigger,
    UsageLimitsSpec,
    VerificationResult,
)
from ..state.file_store import FileStore
from .scheduler import advance_after_fire, next_run


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _render_prompt(template: str, params: dict[str, Any]) -> str:
    try:
        return template.format(**params)
    except (KeyError, IndexError, ValueError):
        return template + "\n\nParameters:\n" + json.dumps(params, indent=2)


class TaskService:
    def __init__(
        self,
        store: FileStore,
        executor: Any | None = None,
        flow_agent_factory: Callable[..., Agent] | None = None,
    ):
        self.store = store
        self._executor = executor
        self._flow_agent_factory = flow_agent_factory

    @property
    def executor(self):
        if self._executor is None:
            from ..sandbox.execute import CodeExecutor

            self._executor = CodeExecutor()
        return self._executor

    def executor_for(self, limits: UsageLimitsSpec):
        if self._executor is not None:
            return self._executor
        from ..sandbox.execute import CodeExecutor

        updates = {}
        if limits.sandbox_timeout_seconds is not None:
            updates["timeout_seconds"] = limits.sandbox_timeout_seconds
        if limits.sandbox_memory_mb is not None:
            updates["memory_mb"] = limits.sandbox_memory_mb
        if not updates:
            return self.executor
        return CodeExecutor(get_config().sandbox.model_copy(update=updates))

    def flow_agent(self, role: str, tools: list[str] | None = None) -> Agent:
        if self._flow_agent_factory is not None:
            return self._flow_agent_factory(role, tools)
        from ..agents.quant_developer import create_quant_developer_agent

        return create_quant_developer_agent(tools=tools)

    def create_draft(
        self,
        name: str,
        description: str,
        spec: TaskSpec,
        trigger: Trigger | None = None,
        limits: UsageLimitsSpec | None = None,
    ) -> TaskDraft:
        draft = TaskDraft(
            id=_new_id("draft"),
            name=name,
            description=description,
            spec=spec,
            trigger=trigger,
            limits=limits or UsageLimitsSpec(),
        )
        self.store.save_draft(draft)
        return draft

    async def verify_draft(
        self,
        draft_id: str,
        sample_params: dict[str, Any] | None = None,
    ) -> VerificationResult:
        draft = self.store.load_draft(draft_id)
        if draft is None:
            raise KeyError(f"Unknown draft: {draft_id}")
        sample = sample_params or (
            draft.spec.params if isinstance(draft.spec, CodeJobSpec) else {}
        )
        errors: list[str] = []
        result: dict[str, Any] = {}
        try:
            if isinstance(draft.spec, CodeJobSpec):
                code = f"params = {sample!r}\n{draft.spec.code}"
                execution = await self.executor_for(draft.limits).execute_python(code)
                result = (
                    execution.model_dump()
                    if hasattr(execution, "model_dump")
                    else dict(execution)
                )
                if not result.get("ok", False):
                    errors.append(result.get("stderr", "Sandbox execution failed"))
            else:
                prompt = _render_prompt(draft.spec.prompt_template, sample)
                run_kwargs = (
                    {
                        "usage_limits": UsageLimits(
                            total_tokens_limit=draft.limits.max_tokens
                        )
                    }
                    if draft.limits.max_tokens
                    else {}
                )
                output = await self.flow_agent(draft.spec.role, draft.spec.tools).run(
                    prompt, **run_kwargs
                )
                result = {"output": str(output.output)}
        except (AgentRunError, OSError, ValueError) as exc:
            errors.append(str(exc))
        verification = VerificationResult(
            ok=not errors,
            sample=sample,
            result=result,
            errors=errors,
        )
        draft.verification = verification
        if verification.ok:
            draft.status = DraftStatus.VERIFIED
        self.store.save_draft(draft)
        return verification

    def approve_draft(self, draft_id: str, *, version: int | None = None) -> Definition:
        draft = self.store.load_draft(draft_id)
        if draft is None:
            raise KeyError(f"Unknown draft: {draft_id}")
        if draft.verification is None or not draft.verification.ok:
            raise ValueError(f"Draft {draft_id} must be verified before approval")
        latest = self.store.latest_definition(draft.id)
        next_version = version or (latest.version + 1 if latest else 1)
        definition = Definition(
            id=draft.id,
            kind=TaskKind.CODE_JOB
            if isinstance(draft.spec, CodeJobSpec)
            else TaskKind.AGENT_FLOW,
            version=next_version,
            spec=draft.spec,
            trigger=draft.trigger,
            limits=draft.limits,
            source_draft_id=draft.id,
        )
        self.store.save_definition(definition)
        draft.status = DraftStatus.APPROVED
        self.store.save_draft(draft)
        return definition

    def schedule_task(
        self,
        name: str,
        definition_id: str,
        *,
        version: int | None = None,
        params: dict[str, Any] | None = None,
        trigger: Trigger | None = None,
        conversation_id: str | None = None,
    ) -> Task:
        definition = (
            self.store.load_definition(definition_id, version)
            if version is not None
            else self.store.latest_definition(definition_id)
        )
        if definition is None:
            raise KeyError(f"Unknown definition: {definition_id}@{version or 'latest'}")
        active_trigger = trigger or definition.trigger
        now = datetime.now(UTC)
        task = Task(
            id=_new_id("task"),
            name=name,
            definition_id=definition.id,
            definition_version=definition.version,
            kind=definition.kind,
            params=params or {},
            status=TaskStatus.SCHEDULED,
            trigger=active_trigger,
            limits=definition.limits,
            next_run_at=next_run(active_trigger, now) if active_trigger else None,
            conversation_id=conversation_id,
        )
        self.store.save_task(task)
        return task

    def get_task(self, task_id: str) -> Task | None:
        return self.store.load_task(task_id)

    def list_tasks(self) -> list[Task]:
        return self.store.list_tasks()

    def cancel_task(self, task_id: str) -> Task:
        task = self.get_task(task_id)
        if task is None:
            raise KeyError(f"Unknown task: {task_id}")
        task.status = TaskStatus.CANCELLED
        self.store.save_task(task)
        return task

    async def run_task(
        self,
        task_id: str,
        *,
        scheduled_for: datetime | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        task = self.get_task(task_id)
        if task is None:
            raise KeyError(f"Unknown task: {task_id}")
        if task.status == TaskStatus.RUNNING:
            return {"task_id": task_id, "skipped": "overlap"}
        if task.status == TaskStatus.CANCELLED:
            return {"task_id": task_id, "skipped": "cancelled"}
        effective_params = {**task.params, **(params or {})}

        definition = self.store.load_definition(
            task.definition_id, task.definition_version
        )
        if definition is None:
            raise KeyError(
                f"Unknown definition: {task.definition_id}@{task.definition_version}"
            )

        now = datetime.now(UTC)
        attempt_number = len(task.attempts) + 1
        attempt = TaskAttempt(
            attempt=attempt_number,
            idempotency_key=f"{task.id}:{(scheduled_for or now).isoformat()}:{attempt_number}",
            scheduled_for=scheduled_for,
        )
        task.status = TaskStatus.RUNNING
        task.attempts.append(attempt)
        self.store.save_task(task)

        result: dict[str, Any] = {}
        error: str | None = None
        max_retries = task.limits.max_retries
        for retry in range(max_retries + 1):
            attempt.retries = retry
            try:
                result = await self._execute(definition, effective_params, task)
                error = None
                break
            except (AgentRunError, OSError, RuntimeError, ValueError) as exc:
                error = str(exc)
                result = {"error": error}

        finished = datetime.now(UTC)
        attempt.finished_at = finished
        attempt.status = TaskStatus.FAILED if error else TaskStatus.SUCCEEDED
        attempt.result = result
        attempt.error = error
        task.last_run_at = finished
        task.result = result
        task.error = error
        task.status = TaskStatus.FAILED if error else TaskStatus.SUCCEEDED
        if task.trigger is not None and error is None:
            task.next_run_at = advance_after_fire(
                task.trigger, scheduled_for or now, finished
            )
            if task.next_run_at is not None:
                task.status = TaskStatus.SCHEDULED
        self.store.save_task(task)
        return {"task_id": task_id, **result}

    async def _execute(
        self,
        definition: Definition,
        params: dict[str, Any],
        task: Task | None = None,
    ) -> dict[str, Any]:
        limits = task.limits if task is not None else definition.limits
        if isinstance(definition.spec, CodeJobSpec):
            code = f"params = {params!r}\n{definition.spec.code}"
            execution = await self.executor_for(limits).execute_python(code)
            return (
                execution.model_dump()
                if hasattr(execution, "model_dump")
                else dict(execution)
            )

        prompt = _render_prompt(definition.spec.prompt_template, params)
        run_kwargs: dict[str, Any] = {}
        if limits.max_tokens:
            run_kwargs["usage_limits"] = UsageLimits(
                total_tokens_limit=limits.max_tokens
            )
        conversation: Conversation | None = None
        if task and task.conversation_id:
            conversation = self.store.load_conversation(task.conversation_id)
            if conversation is not None:
                run_kwargs["conversation"] = conversation
        output = await self.flow_agent(definition.spec.role, definition.spec.tools).run(
            prompt, **run_kwargs
        )
        if conversation is not None and task is not None and task.conversation_id:
            self.store.save_conversation(task.conversation_id, output.conversation)
        return {"output": str(output.output)}
