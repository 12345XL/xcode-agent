from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from xcode_agent.llm.client import LLMClient
from xcode_agent.planning import Planner
from xcode_agent.platform.config import PlatformConfig
from xcode_agent.platform_api.auth import validate_local_only, validate_local_server_host
from xcode_agent.platform_api.errors import PlatformAPIError
from xcode_agent.platform_api.routes import PlatformRoutes
from xcode_agent.platform_api.schemas import APIResponse


class LocalPlatformAPI:
    def __init__(
        self,
        *,
        root: str | Path,
        config: PlatformConfig | None = None,
        llm_client: LLMClient | None = None,
        planner: Planner | None = None,
    ) -> None:
        self.config = config or PlatformConfig.default()
        validate_local_only(self.config)
        self.routes = PlatformRoutes(
            root,
            config=self.config,
            llm_client=llm_client,
            planner=planner,
        )

    def handle(self, method: str, path: str, payload: dict[str, Any] | None = None) -> APIResponse:
        payload = payload or {}
        parts = [part for part in path.strip("/").split("/") if part]
        try:
            if method == "POST" and parts == ["runs"]:
                return self.routes.create_run(payload)
            if method == "GET" and len(parts) == 2 and parts[0] == "runs":
                return self.routes.get_run(parts[1])
            if (
                method == "GET"
                and len(parts) == 3
                and parts[0] == "runs"
                and parts[2] == "checkpoints"
            ):
                return self.routes.get_run_checkpoints(parts[1])
            if (
                method == "GET"
                and len(parts) == 3
                and parts[0] == "runs"
                and parts[2] == "events"
            ):
                return self.routes.get_run_events(parts[1])
            if method == "POST" and parts == ["plans"]:
                return self.routes.create_plan(payload)
            if method == "GET" and len(parts) == 2 and parts[0] == "plans":
                return self.routes.get_plan(parts[1])
            if method == "GET" and parts == ["skills"]:
                return self.routes.list_skills()
            if method == "GET" and len(parts) == 2 and parts[0] == "skills":
                return self.routes.get_skill(parts[1])
            if method == "GET" and parts == ["workspaces"]:
                return self.routes.list_workspaces()
            if method == "POST" and parts == ["workspaces"]:
                return self.routes.register_workspace(payload)
            if (
                method == "POST"
                and len(parts) == 3
                and parts[0] == "patches"
                and parts[2] == "approve"
            ):
                return self.routes.approve_patch(parts[1], payload)
            if (
                method == "POST"
                and len(parts) == 3
                and parts[0] == "patches"
                and parts[2] == "rollback"
            ):
                return self.routes.rollback_patch(parts[1])
        except PlatformAPIError as exc:
            return APIResponse(ok=False, metadata={"error_code": exc.error_code, "error": str(exc)})
        return APIResponse(ok=False, metadata={"error_code": "platform_api.route_not_found"})


class LocalPlatformServer:
    def __init__(
        self,
        api: LocalPlatformAPI,
        *,
        host: str = "127.0.0.1",
        port: int = 8765,
        allow_remote: bool = False,
    ) -> None:
        validate_local_server_host(host, allow_remote=allow_remote)
        self.api = api
        self.host = host
        self.port = port
        self._server: ThreadingHTTPServer | None = None

    def serve_forever(self) -> None:
        handler = self._handler_class()
        self._server = ThreadingHTTPServer((self.host, self.port), handler)
        self._server.serve_forever()

    def shutdown(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        api = self.api

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self._dispatch("GET")

            def do_POST(self) -> None:
                self._dispatch("POST")

            def log_message(self, format: str, *args: Any) -> None:
                return None

            def _dispatch(self, method: str) -> None:
                payload: dict[str, Any] = {}
                if method == "POST":
                    length = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(length) if length else b"{}"
                    payload = json.loads(raw.decode("utf-8") or "{}")
                response = api.handle(method, self.path, payload)
                body = json.dumps(response.to_dict(), ensure_ascii=False).encode("utf-8")
                status = 200 if response.ok else 400
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        return Handler


def create_local_api(root: str | Path, config: PlatformConfig | None = None) -> LocalPlatformAPI:
    return LocalPlatformAPI(root=root, config=config)
