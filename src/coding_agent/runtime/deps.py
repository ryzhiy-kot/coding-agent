from dataclasses import dataclass

from pydantic_ai import UsageLimits

from ..state.file_store import FileStore
from .service import TaskService


@dataclass
class ConversationDeps:
    store: FileStore
    service: TaskService
    conversation_id: str
    limits: UsageLimits | None = None
