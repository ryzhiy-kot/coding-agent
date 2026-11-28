import json
from typing import Any

from pydantic_ai import RunContext

from ..runtime.deps import ConversationDeps
from ..schemas.tasks import (
    AgentFlowSpec,
    CodeJobSpec,
    Trigger,
    UsageLimitsSpec,
)


def _dump(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, default=str)


async def draft_code_job(
    ctx: RunContext[ConversationDeps],
    name: str,
    description: str,
    code: str,
    params: dict[str, Any] | None = None,
    cron: str | None = None,
    timezone: str = "UTC",
    sample_params: dict[str, Any] | None = None,
    max_bytes_scanned: int | None = None,
) -> str:
    """Draft and verify a deterministic recurring Python job."""
    service = ctx.deps.service
    draft = service.create_draft(
        name=name,
        description=description,
        spec=CodeJobSpec(code=code, params=params or {}),
        trigger=Trigger(cron=cron, timezone=timezone) if cron else None,
        limits=UsageLimitsSpec(max_bytes_scanned=max_bytes_scanned),
    )
    verification = await service.verify_draft(draft.id, sample_params or params or {})
    return _dump(
        {
            "draft_id": draft.id,
            "status": "verified" if verification.ok else "draft",
            "verification": verification.model_dump(mode="json"),
            "artifacts": verification.result.get("artifacts", []),
            "limits": draft.limits.model_dump(mode="json"),
            "next_step": "approve_and_schedule after user approval",
        }
    )


async def draft_agent_flow(
    ctx: RunContext[ConversationDeps],
    name: str,
    description: str,
    prompt_template: str,
    role: str = "quant_developer",
    tools: list[str] | None = None,
    cron: str | None = None,
    timezone: str = "UTC",
    sample_params: dict[str, Any] | None = None,
) -> str:
    """Draft and verify a recurring agent flow with a fixed prompt."""
    service = ctx.deps.service
    draft = service.create_draft(
        name=name,
        description=description,
        spec=AgentFlowSpec(
            prompt_template=prompt_template,
            role=role,
            tools=tools or [],
        ),
        trigger=Trigger(cron=cron, timezone=timezone) if cron else None,
    )
    verification = await service.verify_draft(draft.id, sample_params or {})
    return _dump(
        {
            "draft_id": draft.id,
            "status": "verified" if verification.ok else "draft",
            "verification": verification.model_dump(mode="json"),
            "artifacts": verification.result.get("artifacts", []),
            "limits": draft.limits.model_dump(mode="json"),
            "next_step": "approve_and_schedule after user approval",
        }
    )


async def verify_task_draft(
    ctx: RunContext[ConversationDeps],
    draft_id: str,
    sample_params: dict[str, Any] | None = None,
) -> str:
    """Re-run a draft on a bounded sample and return its verification result."""
    verification = await ctx.deps.service.verify_draft(draft_id, sample_params or {})
    return _dump(verification.model_dump(mode="json"))


async def approve_and_schedule(
    ctx: RunContext[ConversationDeps],
    draft_id: str,
    params: dict[str, Any] | None = None,
    cron: str | None = None,
    timezone: str = "UTC",
    manual: bool = False,
    approved: bool = False,
) -> str:
    """Freeze a verified draft as a versioned definition and create a Task."""
    if not approved:
        return _dump(
            {"error": "Explicit user approval is required; pass approved=true"}
        )
    service = ctx.deps.service
    definition = service.approve_draft(draft_id)
    trigger = None
    if not manual:
        trigger = Trigger(cron=cron, timezone=timezone) if cron else definition.trigger
    task = service.schedule_task(
        name=definition.id,
        definition_id=definition.id,
        version=definition.version,
        params=params or {},
        trigger=trigger,
        conversation_id=ctx.deps.conversation_id,
    )
    return _dump(
        {
            "definition_id": definition.id,
            "definition_version": definition.version,
            "task_id": task.id,
            "status": task.status,
            "next_run_at": task.next_run_at,
        }
    )


async def run_task_now(
    ctx: RunContext[ConversationDeps],
    task_id_or_name: str,
    params: dict[str, Any] | None = None,
) -> str:
    """Run an approved Task immediately; params override stored params for this run."""
    service = ctx.deps.service
    task = service.get_task(task_id_or_name)
    if task is None:
        task = next(
            (t for t in service.list_tasks() if t.name == task_id_or_name), None
        )
    if task is None:
        return _dump({"error": f"Unknown task: {task_id_or_name}"})
    return _dump(await service.run_task(task.id, params=params or {}))


async def get_task_status(
    ctx: RunContext[ConversationDeps],
    task_id: str,
) -> str:
    """Show the current state and attempts of a Task."""
    task = ctx.deps.service.get_task(task_id)
    if task is None:
        return _dump({"error": f"Unknown task: {task_id}"})
    return _dump(task.model_dump(mode="json"))


async def list_scheduled_tasks(ctx: RunContext[ConversationDeps]) -> str:
    """List all Tasks with their status and next run time."""
    tasks = [
        {
            "id": task.id,
            "name": task.name,
            "status": task.status,
            "next_run_at": task.next_run_at,
            "definition": f"{task.definition_id}@v{task.definition_version}",
        }
        for task in ctx.deps.service.list_tasks()
    ]
    return _dump(tasks)


async def delegate_to_quant_developer(
    ctx: RunContext[ConversationDeps],
    query: str,
) -> str:
    """Delegate code drafting or sandbox work to the Quant Developer Agent."""
    from . import get_quant_developer

    agent = get_quant_developer()
    run_kwargs = {"usage": ctx.usage}
    if ctx.deps.limits is not None:
        run_kwargs["usage_limits"] = ctx.deps.limits
    result = await agent.run(query, **run_kwargs)
    return str(result.output)


async def delegate_to_analysis_flow(
    ctx: RunContext[ConversationDeps],
    query: str,
    context: dict[str, Any] | None = None,
) -> str:
    """Delegate a PnL investigation to the existing Root analysis flow."""
    from . import get_root_agent

    agent = get_root_agent()
    run_kwargs = {"deps": context or {}, "usage": ctx.usage}
    if ctx.deps.limits is not None:
        run_kwargs["usage_limits"] = ctx.deps.limits
    result = await agent.run(query, **run_kwargs)
    return str(result.output)
