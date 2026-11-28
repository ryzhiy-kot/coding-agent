from pydantic_ai import Agent, ToolOutput
from pydantic_ai.models import Model

from ..config.providers import build_model
from ..tools.financial_tools import (
    bq_safe_query,
    execute_python,
    get_artifact_metadata,
    search_news,
)

QUANT_DEVELOPER_SYSTEM_PROMPT = """
You are the Quant Developer Agent.

You draft deterministic Python for recurring research jobs. You own code generation,
sandbox verification, and artifact production. You do not own PnL domain conclusions;
delegate those to the Financial Analyst flow when interpretation is needed.

Working rules:
- Write small, self-contained Python scripts. A scheduled run receives a `params` dict.
- Read data through the allowlisted guarded tools only. Never invent data.
- Test every draft in the sandbox on a bounded historical sample before proposing it.
- Return previews and artifact URIs, never full datasets.
- State required parameters, expected outputs, and cost limits explicitly.
- Never schedule a job yourself. A human must approve the verified draft.
""".strip()


def create_quant_developer_agent(
    model: Model | None = None,
    tools: list[str] | None = None,
) -> Agent:
    agent = Agent(
        model=model or build_model("quant_developer"),
        system_prompt=QUANT_DEVELOPER_SYSTEM_PROMPT,
        output_type=ToolOutput(
            str,
            name="final_answer",
            description="The verified code or analysis answer.",
            strict=False,
        ),
        retries=2,
        name="quant_developer",
    )
    available = {
        "execute_python": execute_python,
        "bq_safe_query": bq_safe_query,
        "search_news": search_news,
        "get_artifact_metadata": get_artifact_metadata,
    }
    selected = tools if tools is not None else list(available)
    for name in selected:
        agent.tool(available[name], name=name)
    return agent
