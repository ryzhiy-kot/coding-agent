import asyncio
from datetime import UTC, datetime

from coding_agent.runtime.scheduler import Scheduler, advance_after_fire, next_run
from coding_agent.schemas.tasks import Task, TaskKind, Trigger
from coding_agent.state.file_store import FileStore


def test_next_run_respects_timezone():
    trigger = Trigger(cron="0 2 * * *", timezone="Europe/London")
    after = datetime(2026, 1, 15, 3, 0, tzinfo=UTC)
    assert next_run(trigger, after) == datetime(2026, 1, 16, 2, 0, tzinfo=UTC)


def test_advance_after_fire_skips_missed_runs():
    trigger = Trigger(cron="0 2 * * *", timezone="UTC")
    scheduled_for = datetime(2026, 1, 14, 2, 0, tzinfo=UTC)
    now = datetime(2026, 1, 16, 3, 0, tzinfo=UTC)
    assert advance_after_fire(trigger, scheduled_for, now) == datetime(
        2026, 1, 17, 2, 0, tzinfo=UTC
    )
    assert advance_after_fire(
        Trigger(cron="0 2 * * *", skip_missed=False), scheduled_for, now
    ) == datetime(2026, 1, 17, 2, 0, tzinfo=UTC)


class DummyService:
    def __init__(self, store):
        self.store = store
        self.calls = []

    async def run_task(self, task_id, scheduled_for=None):
        self.calls.append((task_id, scheduled_for))


def test_tick_fires_due_task_and_persists_next_run(tmp_path):
    store = FileStore(tmp_path)
    trigger = Trigger(cron="0 2 * * *", timezone="UTC")
    task = Task(
        id="task-1",
        name="daily",
        definition_id="daily",
        definition_version=1,
        kind=TaskKind.CODE_JOB,
        trigger=trigger,
        next_run_at=datetime(2026, 1, 15, 2, 0, tzinfo=UTC),
    )
    store.save_task(task)
    service = DummyService(store)
    now = datetime(2026, 1, 15, 2, 0, 1, tzinfo=UTC)

    assert asyncio.run(Scheduler(service).tick(now)) == ["task-1"]
    assert service.calls == [("task-1", datetime(2026, 1, 15, 2, 0, tzinfo=UTC))]
    updated = store.load_task("task-1")
    assert updated is not None
    assert updated.next_run_at == datetime(2026, 1, 16, 2, 0, tzinfo=UTC)
