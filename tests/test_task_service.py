import asyncio

import pytest
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

from coding_agent.runtime.service import TaskService
from coding_agent.schemas.financial import CodeExecResult
from coding_agent.schemas.tasks import AgentFlowSpec, CodeJobSpec, Trigger
from coding_agent.state.file_store import FileStore


class FakeExecutor:
    def __init__(self, ok: bool = True):
        self.ok = ok
        self.codes = []

    async def execute_python(self, code):
        self.codes.append(code)
        return CodeExecResult(ok=self.ok, stdout="ok", stderr="" if self.ok else "boom")


def test_code_job_verified_approved_scheduled_and_run(tmp_path):
    store = FileStore(tmp_path)
    executor = FakeExecutor()
    service = TaskService(store, executor=executor)

    draft = service.create_draft(
        "PNL outliers",
        "Find outliers",
        CodeJobSpec(code="print(params['days'])"),
        Trigger(cron="0 2 * * *", timezone="UTC"),
    )
    assert asyncio.run(service.verify_draft(draft.id)).ok
    definition = service.approve_draft(draft.id)
    assert definition.version == 1

    task = service.schedule_task(definition.id, definition.id, params={"days": 1})
    assert task.next_run_at is not None

    result = asyncio.run(service.run_task(task.id))
    assert result["ok"] is True
    updated = service.get_task(task.id)
    assert updated is not None
    assert updated.status == "scheduled"
    assert len(updated.attempts) == 1
    assert updated.attempts[0].status == "succeeded"
    assert "params = {'days': 1}" in executor.codes[-1]


def test_unverified_draft_cannot_be_approved(tmp_path):
    service = TaskService(FileStore(tmp_path), executor=FakeExecutor(ok=False))
    draft = service.create_draft("bad", "", CodeJobSpec(code="raise ValueError()"))
    verification = asyncio.run(service.verify_draft(draft.id))
    assert not verification.ok
    with pytest.raises(ValueError, match="verified"):
        service.approve_draft(draft.id)


def test_agent_flow_runs_with_injected_model(tmp_path, monkeypatch):
    monkeypatch.setenv("PYDANTIC_AI_NO_BANNER", "1")
    service = TaskService(
        FileStore(tmp_path),
        flow_agent_factory=lambda role, tools=None: Agent(TestModel(), name=role),
    )
    draft = service.create_draft(
        "Morning review",
        "Review news",
        AgentFlowSpec(prompt_template="Review {topic}", role="quant_developer"),
    )
    assert asyncio.run(service.verify_draft(draft.id)).ok
    definition = service.approve_draft(draft.id)
    task = service.schedule_task(definition.id, definition.id, params={"topic": "tech"})
    result = asyncio.run(service.run_task(task.id))
    assert result["output"]
    updated = service.get_task(task.id)
    assert updated is not None
    assert updated.status == "succeeded"
