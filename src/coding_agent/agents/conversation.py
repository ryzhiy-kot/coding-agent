from pydantic_ai import Agent, ToolOutput
from pydantic_ai.models import Model

from ..config.providers import build_model
from ..runtime.deps import ConversationDeps
from ..tools.task_tools import (
    approve_and_schedule,
    delegate_to_analysis_flow,
    delegate_to_quant_developer,
    draft_agent_flow,
    draft_code_job,
    get_task_status,
    list_scheduled_tasks,
    run_task_now,
    verify_task_draft,
)

CONVERSATION_AGENT_SYSTEM_PROMPT = """
You are the Conversation Agent, the only direct interface to the user.

You keep the thread context and decide whether to answer, delegate, draft a job, or
manage a Task. Existing Root, Financial Analyst, and Quant Developer agents are
callable flows behind you; you do not replace them.

Available capabilities:
- Delegate PnL/exposure/news investigations to `delegate_to_analysis_flow`.
- Delegate code drafting and sandbox work to `delegate_to_quant_developer`.
- Draft deterministic Python jobs with `draft_code_job`.
- Draft recurring agent flows with a fixed prompt using `draft_agent_flow`.
- Verify drafts on a bounded sample before asking for approval.
- Only after the user explicitly approves, call `approve_and_schedule` with `approved=true`.
- Use `run_task_now`, `get_task_status`, and `list_scheduled_tasks` for Task control.

Rules:
- Clarify ambiguous requests before drafting.
- Never approve or schedule without explicit user approval.
- Prefer cron-only schedules in an IANA timezone; no event triggers or one-shot jobs.
- Tell the user when a draft failed verification and why.
""".strip()


def create_conversation_agent(model: Model | None = None) -> Agent[ConversationDeps]:
    agent = Agent[ConversationDeps](
        model=model or build_model("conversation"),
        deps_type=ConversationDeps,
        system_prompt=CONVERSATION_AGENT_SYSTEM_PROMPT,
        output_type=ToolOutput(
            str,
            name="reply",
            description="The user-facing reply or confirmation request.",
            strict=False,
        ),
        retries=2,
        name="conversation",
    )
    agent.tool(delegate_to_analysis_flow, name="delegate_to_analysis_flow")
    agent.tool(delegate_to_quant_developer, name="delegate_to_quant_developer")
    agent.tool(draft_code_job, name="draft_code_job")
    agent.tool(draft_agent_flow, name="draft_agent_flow")
    agent.tool(verify_task_draft, name="verify_task_draft")
    agent.tool(approve_and_schedule, name="approve_and_schedule")
    agent.tool(run_task_now, name="run_task_now")
    agent.tool(get_task_status, name="get_task_status")
    agent.tool(list_scheduled_tasks, name="list_scheduled_tasks")
    return agent
