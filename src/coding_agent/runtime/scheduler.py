import asyncio
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from croniter import croniter

from ..schemas.tasks import Trigger


def next_run(trigger: Trigger, after: datetime | None = None) -> datetime | None:
    zone = ZoneInfo(trigger.timezone)
    base = (after or datetime.now(UTC)).astimezone(zone)
    candidate = croniter(trigger.cron, base).get_next(datetime).replace(tzinfo=zone)
    start_at = trigger.start_at.astimezone(zone) if trigger.start_at else None
    while start_at and candidate < start_at:
        candidate = (
            croniter(trigger.cron, candidate).get_next(datetime).replace(tzinfo=zone)
        )
    if trigger.end_at and candidate > trigger.end_at.astimezone(zone):
        return None
    return candidate.astimezone(UTC)


def advance_after_fire(
    trigger: Trigger, scheduled_for: datetime, now: datetime
) -> datetime | None:
    if trigger.skip_missed:
        candidate = scheduled_for
        while candidate is not None and candidate <= now:
            candidate = next_run(trigger, candidate)
        return candidate
    return next_run(trigger, now)


class Scheduler:
    def __init__(self, service, tick_seconds: float = 5.0):
        self.service = service
        self.tick_seconds = tick_seconds

    async def tick(self, now: datetime | None = None) -> list[str]:
        now = now or datetime.now(UTC)
        fired = []
        for task in self.service.store.list_tasks():
            if task.status != "scheduled" or task.trigger is None:
                continue
            if task.next_run_at is None:
                task.next_run_at = next_run(task.trigger, now)
                self.service.store.save_task(task)
                continue
            if task.next_run_at > now:
                continue
            scheduled_for = task.next_run_at
            task.next_run_at = advance_after_fire(task.trigger, scheduled_for, now)
            self.service.store.save_task(task)
            await self.service.run_task(task.id, scheduled_for=scheduled_for)
            fired.append(task.id)
        return fired

    async def serve_forever(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(self.tick_seconds)
