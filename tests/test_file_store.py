import asyncio

import pytest
from pydantic_ai import Agent, ConversationTypeAdapter
from pydantic_ai.models.test import TestModel

from coding_agent.schemas.tasks import (
    AgentFlowSpec,
    CodeJobSpec,
    Definition,
    Task,
    TaskDraft,
    TaskKind,
    Trigger,
)
from coding_agent.state.file_store import FileStore


def test_draft_definition_task_round_trip(tmp_path):
    store = FileStore(tmp_path)
    draft = TaskDraft(
        id="pnl-outliers",
        name="PNL outliers",
        spec=CodeJobSpec(code="print('ok')", params={"days": 1}),
    )
    store.save_draft(draft)

    loaded = store.load_draft(draft.id)
    assert loaded is not None
    assert loaded.spec.code == "print('ok')"
    assert [item.id for item in store.list_drafts()] == ["pnl-outliers"]

    definition = Definition(
        id=draft.id,
        kind=TaskKind.CODE_JOB,
        version=1,
        spec=draft.spec,
        source_draft_id=draft.id,
    )
    store.save_definition(definition)
    task = Task(
        id="task-1",
        name=draft.name,
        definition_id=definition.id,
        definition_version=1,
        kind=TaskKind.CODE_JOB,
        trigger=Trigger(cron="0 2 * * *", timezone="Europe/London"),
    )
    store.save_task(task)

    with pytest.raises(FileExistsError):
        store.save_definition(definition)
    assert store.load_definition("pnl-outliers", 1) == definition
    assert store.load_task("task-1") == task
    assert [item.id for item in store.list_tasks()] == ["task-1"]


def test_latest_definition_returns_highest_version(tmp_path):
    store = FileStore(tmp_path)
    for version in (1, 2, 3):
        store.save_definition(
            Definition(
                id="review",
                kind=TaskKind.AGENT_FLOW,
                version=version,
                spec=AgentFlowSpec(prompt_template=f"prompt {version}"),
            )
        )
    latest = store.latest_definition("review")
    assert latest is not None
    assert latest.version == 3


def test_conversation_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("PYDANTIC_AI_NO_BANNER", "1")
    store = FileStore(tmp_path)
    agent = Agent(TestModel(), name="conversation")

    result = asyncio.run(agent.run("first question"))
    store.save_conversation("thread-1", result.conversation)

    loaded = store.load_conversation("thread-1")
    assert loaded is not None
    assert ConversationTypeAdapter.dump_json(
        loaded
    ) == ConversationTypeAdapter.dump_json(result.conversation)
