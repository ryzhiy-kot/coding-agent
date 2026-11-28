import threading

import httpx

from coding_agent.runtime.http import create_server
from coding_agent.runtime.service import TaskService
from coding_agent.state.file_store import FileStore


def test_http_api_exposes_health_and_tasks(tmp_path):
    server = create_server(TaskService(FileStore(tmp_path)), "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        health = httpx.get(f"http://127.0.0.1:{port}/health", timeout=2)
        tasks = httpx.get(f"http://127.0.0.1:{port}/tasks", timeout=2)
        assert health.json() == {"ok": True}
        assert tasks.json() == {"tasks": []}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
