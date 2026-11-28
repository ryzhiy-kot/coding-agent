import asyncio

from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from coding_agent.agents.conversation import create_conversation_agent
from coding_agent.agents.quant_developer import create_quant_developer_agent
from coding_agent.runtime.deps import ConversationDeps
from coding_agent.runtime.service import TaskService
from coding_agent.schemas.financial import CodeExecResult
from coding_agent.state.file_store import FileStore


class FakeExecutor:
    async def execute_python(self, code):
        return CodeExecResult(ok=True, stdout="ok")


def test_quant_developer_has_sandbox_and_data_tools(monkeypatch):
    monkeypatch.setenv("PYDANTIC_AI_NO_BANNER", "1")
    seen = {}

    def model_function(messages, info):
        seen["names"] = {tool.name for tool in info.function_tools}
        return ModelResponse(parts=[ToolCallPart("final_answer", {"response": "ok"})])

    agent = create_quant_developer_agent(FunctionModel(model_function))
    asyncio.run(agent.run("Show tools"))
    assert {"execute_python", "bq_safe_query", "search_news"} <= seen["names"]


def test_quant_developer_honours_allowlisted_tools(monkeypatch):
    monkeypatch.setenv("PYDANTIC_AI_NO_BANNER", "1")
    seen = {}

    def model_function(messages, info):
        seen["names"] = {tool.name for tool in info.function_tools}
        return ModelResponse(parts=[ToolCallPart("final_answer", {"response": "ok"})])

    agent = create_quant_developer_agent(
        FunctionModel(model_function), tools=["search_news"]
    )
    asyncio.run(agent.run("Show tools"))
    assert seen["names"] == {"search_news"}


def test_conversation_agent_can_draft_and_verify_code_job(tmp_path, monkeypatch):
    monkeypatch.setenv("PYDANTIC_AI_NO_BANNER", "1")
    store = FileStore(tmp_path)
    service = TaskService(store, executor=FakeExecutor())
    calls = 0

    def model_function(messages, info):
        nonlocal calls
        calls += 1
        if calls == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        "draft_code_job",
                        {
                            "name": "PNL outliers",
                            "description": "Daily outlier scan",
                            "code": "print(params)",
                            "cron": "0 2 * * *",
                            "timezone": "UTC",
                        },
                    )
                ]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(
                    "reply", {"response": "Draft verified; awaiting approval."}
                )
            ]
        )

    agent = create_conversation_agent(FunctionModel(model_function))
    result = asyncio.run(
        agent.run(
            "Draft a daily PNL outlier job",
            deps=ConversationDeps(store, service, "thread-1"),
        )
    )

    assert "awaiting approval" in result.output
    drafts = store.list_drafts()
    assert len(drafts) == 1
    assert drafts[0].verification is not None
    assert drafts[0].verification.ok
