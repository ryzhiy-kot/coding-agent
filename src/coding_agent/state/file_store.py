import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel
from pydantic_ai import ConversationTypeAdapter
from pydantic_ai.conversation import Conversation

from ..schemas.tasks import CodeJobSpec, Definition, Task, TaskDraft, TaskKind

T = TypeVar("T", bound=BaseModel)


class FileStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        for name in ("conversations", "drafts", "definitions", "tasks", "artifacts"):
            (self.root / name).mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _write(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(content, encoding="utf-8")
        os.replace(temp, path)

    @classmethod
    def _save_model(cls, path: Path, model: BaseModel) -> None:
        cls._write(path, model.model_dump_json(indent=2))

    @staticmethod
    def _load_model(path: Path, model_type: type[T]) -> T | None:
        if not path.exists():
            return None
        return model_type.model_validate_json(path.read_text(encoding="utf-8"))

    def save_conversation(
        self, conversation_id: str, conversation: Conversation
    ) -> None:
        payload = ConversationTypeAdapter.dump_json(conversation)
        self._write(
            self.root / "conversations" / f"{conversation_id}.json",
            payload.decode("utf-8"),
        )

    def load_conversation(self, conversation_id: str) -> Conversation | None:
        path = self.root / "conversations" / f"{conversation_id}.json"
        if not path.exists():
            return None
        return ConversationTypeAdapter.validate_json(path.read_bytes())

    def save_draft(self, draft: TaskDraft) -> None:
        directory = self.root / "drafts" / draft.id
        self._save_model(directory / "spec.json", draft)
        if isinstance(draft.spec, CodeJobSpec):
            self._write(directory / "source.py", draft.spec.code)

    def load_draft(self, draft_id: str) -> TaskDraft | None:
        return self._load_model(
            self.root / "drafts" / draft_id / "spec.json", TaskDraft
        )

    def list_drafts(self) -> list[TaskDraft]:
        drafts = []
        for path in sorted((self.root / "drafts").glob("*/spec.json")):
            draft = self._load_model(path, TaskDraft)
            if draft is not None:
                drafts.append(draft)
        return drafts

    def save_definition(self, definition: Definition) -> None:
        group = "code" if definition.kind == TaskKind.CODE_JOB else "flows"
        directory = (
            self.root / "definitions" / group / definition.id / f"v{definition.version}"
        )
        if (directory / "spec.json").exists():
            raise FileExistsError(
                f"Definition {definition.id}@{definition.version} already exists"
            )
        self._save_model(directory / "spec.json", definition)
        if isinstance(definition.spec, CodeJobSpec):
            self._write(directory / "script.py", definition.spec.code)

    def load_definition(self, definition_id: str, version: int) -> Definition | None:
        for group in ("code", "flows"):
            definition = self._load_model(
                self.root
                / "definitions"
                / group
                / definition_id
                / f"v{version}"
                / "spec.json",
                Definition,
            )
            if definition is not None:
                return definition
        return None

    def latest_definition(self, definition_id: str) -> Definition | None:
        versions = []
        for group in ("code", "flows"):
            directory = self.root / "definitions" / group / definition_id
            for path in directory.glob("v*"):
                if path.name.startswith("v") and path.name[1:].isdigit():
                    versions.append(int(path.name[1:]))
        if not versions:
            return None
        return self.load_definition(definition_id, max(versions))

    def save_task(self, task: Task) -> None:
        self._save_model(self.root / "tasks" / f"{task.id}.json", task)

    def load_task(self, task_id: str) -> Task | None:
        return self._load_model(self.root / "tasks" / f"{task_id}.json", Task)

    def list_tasks(self) -> list[Task]:
        tasks = []
        for path in sorted((self.root / "tasks").glob("*.json")):
            task = self._load_model(path, Task)
            if task is not None:
                tasks.append(task)
        return tasks
