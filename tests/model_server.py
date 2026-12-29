"""A server with local models for the tests."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class ModelServer:
    """Lists models like Ollama."""

    def __init__(self) -> None:
        self.models = ["qwen:latest", "gemma"]
        self.context = 4096
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                name = {"name": outer.models[0], "context_length": outer.context}
                answers = {
                    "/v1/models": {"data": [{"id": each} for each in outer.models]},
                    "/api/ps": {"models": [name]},
                }
                body = json.dumps(answers.get(self.path)).encode()
                self.send_response(200 if self.path in answers else 404)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
