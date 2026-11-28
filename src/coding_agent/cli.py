import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

from pydantic_ai import UsageLimits

from .agents.conversation import create_conversation_agent
from .config.providers import (
    check_unsloth_provider,
    resolve_model_spec,
    set_provider_overrides,
)
from .config.settings import get_config
from .runtime.deps import ConversationDeps
from .runtime.http import serve_forever
from .runtime.service import TaskService
from .state.file_store import FileStore


def _service(state_dir: str) -> TaskService:
    return TaskService(FileStore(Path(state_dir)))


def _json_arg(value: str | None) -> dict[str, Any]:
    return json.loads(value) if value else {}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="coding-agent")
    parser.add_argument("--state-dir", default=None, help="Override runtime.state_dir")
    parser.add_argument("--provider", choices=["gemini", "unsloth"], default=None)
    parser.add_argument("--model", default=None)
    subparsers = parser.add_subparsers(dest="command", required=True)

    chat = subparsers.add_parser("chat", help="Interactive conversation")
    chat.add_argument("--conversation-id", default="default")
    chat.add_argument("--max-tokens", type=int, default=None)

    daemon = subparsers.add_parser(
        "daemon", help="Run scheduler and localhost HTTP API"
    )
    daemon.add_argument("--host", default=None)
    daemon.add_argument("--port", type=int, default=None)

    tasks = subparsers.add_parser("task", help="Manage Tasks")
    task_actions = tasks.add_subparsers(dest="action", required=True)
    task_actions.add_parser("list")
    show = task_actions.add_parser("show")
    show.add_argument("task_id")
    run = task_actions.add_parser("run")
    run.add_argument("task_id")
    run.add_argument("--params", default=None)
    cancel = task_actions.add_parser("cancel")
    cancel.add_argument("task_id")
    schedule = task_actions.add_parser("schedule")
    schedule.add_argument("name")
    schedule.add_argument("definition_id")
    schedule.add_argument("--version", type=int, default=None)
    schedule.add_argument("--params", default=None)
    schedule.add_argument("--cron", default=None)
    schedule.add_argument("--timezone", default="UTC")
    schedule.add_argument("--conversation-id", default=None)

    providers = subparsers.add_parser("provider", help="Inspect model providers")
    provider_actions = providers.add_subparsers(dest="action", required=True)
    check = provider_actions.add_parser("check")
    check.add_argument("--role", default="conversation")

    return parser


def _chat(args: argparse.Namespace) -> int:
    config = get_config()
    service = _service(args.state_dir or config.runtime.state_dir)
    store = service.store
    agent = create_conversation_agent()
    conversation = store.load_conversation(args.conversation_id)
    limits = (
        UsageLimits(total_tokens_limit=args.max_tokens) if args.max_tokens else None
    )
    deps = ConversationDeps(store, service, args.conversation_id, limits)

    print("Type 'exit' or 'quit' to stop.")
    while True:
        try:
            prompt = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if prompt.lower() in {"exit", "quit"}:
            return 0
        if not prompt:
            continue
        run_kwargs: dict[str, Any] = {"deps": deps}
        if conversation is not None:
            run_kwargs["conversation"] = conversation
        if limits is not None:
            run_kwargs["usage_limits"] = limits
        result = asyncio.run(agent.run(prompt, **run_kwargs))
        conversation = result.conversation
        store.save_conversation(args.conversation_id, conversation)
        print(f"agent> {result.output}")


def _daemon(args: argparse.Namespace, config) -> int:
    service = _service(args.state_dir or config.runtime.state_dir)
    serve_forever(
        service,
        args.host or config.runtime.host,
        args.port or config.runtime.port,
    )
    return 0


def _tasks(args: argparse.Namespace) -> int:
    config = get_config()
    service = _service(args.state_dir or config.runtime.state_dir)
    from .schemas.tasks import Trigger

    if args.action == "list":
        print(
            json.dumps(
                [task.model_dump(mode="json") for task in service.list_tasks()],
                indent=2,
                default=str,
            )
        )
    elif args.action == "show":
        task = service.get_task(args.task_id)
        print(
            json.dumps(task.model_dump(mode="json"), indent=2, default=str)
            if task
            else "{}"
        )
    elif args.action == "run":
        print(
            json.dumps(
                asyncio.run(
                    service.run_task(args.task_id, params=_json_arg(args.params))
                ),
                indent=2,
                default=str,
            )
        )
    elif args.action == "cancel":
        print(
            json.dumps(
                service.cancel_task(args.task_id).model_dump(mode="json"),
                indent=2,
                default=str,
            )
        )
    elif args.action == "schedule":
        trigger = Trigger(cron=args.cron, timezone=args.timezone) if args.cron else None
        task = service.schedule_task(
            args.name,
            args.definition_id,
            version=args.version,
            params=_json_arg(args.params),
            trigger=trigger,
            conversation_id=args.conversation_id,
        )
        print(json.dumps(task.model_dump(mode="json"), indent=2, default=str))
    return 0


def _providers(args: argparse.Namespace) -> int:
    if args.action == "check":
        spec = resolve_model_spec(args.role)
        print(json.dumps({"role": args.role, **spec.model_dump()}, indent=2))
        if spec.provider == "unsloth":
            errors = check_unsloth_provider(model=args.model)
            print(json.dumps({"errors": errors}, indent=2))
            return 1 if errors else 0
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = get_config()
    set_provider_overrides(args.provider, args.model)
    if args.provider == "unsloth":
        if not os.environ.get("UNSLOTH_STUDIO_AUTH_TOKEN"):
            parser.error("UNSLOTH_STUDIO_AUTH_TOKEN is required for --provider unsloth")
        errors = check_unsloth_provider(model=args.model)
        if errors:
            parser.error("; ".join(errors))
    if args.command == "chat":
        return _chat(args)
    if args.command == "daemon":
        return _daemon(args, config)
    if args.command == "task":
        return _tasks(args)
    if args.command == "provider":
        return _providers(args)
    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
