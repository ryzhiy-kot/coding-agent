import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from .service import TaskService


def create_server(service: TaskService, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, indent=2, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            if not length:
                return {}
            return json.loads(self.rfile.read(length))

        def do_GET(self):
            path = unquote(urlparse(self.path).path)
            if path == "/health":
                return self._send(200, {"ok": True})
            if path == "/tasks":
                return self._send(
                    200,
                    {
                        "tasks": [
                            task.model_dump(mode="json")
                            for task in service.list_tasks()
                        ]
                    },
                )
            if path.startswith("/tasks/"):
                task = service.get_task(path.removeprefix("/tasks/"))
                if task is None:
                    return self._send(404, {"error": "task not found"})
                return self._send(200, task.model_dump(mode="json"))
            if path == "/drafts":
                return self._send(
                    200,
                    {
                        "drafts": [
                            draft.model_dump(mode="json")
                            for draft in service.store.list_drafts()
                        ]
                    },
                )
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            path = unquote(urlparse(self.path).path)
            body = self._read_json()
            if path.startswith("/tasks/") and path.endswith("/run"):
                task_id = path.removeprefix("/tasks/").removesuffix("/run")
                return self._send(
                    200, asyncio.run(service.run_task(task_id, params=body))
                )
            if path.startswith("/tasks/") and path.endswith("/cancel"):
                task_id = path.removeprefix("/tasks/").removesuffix("/cancel")
                return self._send(
                    200, service.cancel_task(task_id).model_dump(mode="json")
                )
            return self._send(404, {"error": "not found"})

    return ThreadingHTTPServer((host, port), Handler)


def serve_forever(service: TaskService, host: str, port: int) -> None:
    server = create_server(service, host, port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        from .scheduler import Scheduler

        asyncio.run(Scheduler(service).serve_forever())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
