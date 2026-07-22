from __future__ import annotations

import argparse
import json
import mimetypes
import posixpath
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .database import initialize
from .engine import RegMapEngine
from .llm import OpenAICompatibleClient
from .settings import Settings, load_settings


class RegMapHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], handler, *, engine: RegMapEngine, static_dir: Path):
        super().__init__(address, handler)
        self.engine = engine
        self.static_dir = static_dir


class Handler(BaseHTTPRequestHandler):
    server_version = "RegMap/0.1"

    @property
    def engine(self) -> RegMapEngine:
        return self.server.engine  # type: ignore[attr-defined]

    @property
    def static_dir(self) -> Path:
        return self.server.static_dir  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 2_000_000:
            raise ValueError("request too large")
        data = self.rfile.read(length) if length else b"{}"
        return json.loads(data.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/health":
            return self._json({"status": "ok", "service": "RegMap", "version": "0.1.0"})
        if parsed.path == "/api/summary":
            return self._json(self.engine.summary())
        if parsed.path == "/api/topics":
            return self._json(self.engine.topics())
        if parsed.path == "/api/requirements":
            params = urllib.parse.parse_qs(parsed.query)
            return self._json(self.engine.requirements(params.get("topic", [None])[0]))
        if parsed.path == "/api/documents":
            params = urllib.parse.parse_qs(parsed.query)
            query = params.get("query", [""])[0]
            return self._json(self.engine.documents(query))
        return self._static(parsed.path)

    def do_POST(self) -> None:
        try:
            if self.path == "/api/query":
                payload = self._body()
                return self._json(self.engine.query(str(payload.get("question", ""))))
            if self.path == "/api/report":
                payload = self._body()
                report = self.engine.query(str(payload.get("question", "")))["report_markdown"]
                body = report.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="regmap-report.md"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self._json({"error": "not found"}, 404)
        except (ValueError, json.JSONDecodeError) as exc:
            self._json({"error": str(exc)}, 400)
        except Exception as exc:  # keep the demo server responsive and avoid stack trace disclosure
            self._json({"error": "internal server error", "detail": type(exc).__name__}, 500)

    def _static(self, request_path: str) -> None:
        relative = "index.html" if request_path in {"", "/"} else posixpath.normpath(request_path).lstrip("/")
        target = (self.static_dir / relative).resolve()
        if self.static_dir.resolve() not in target.parents and target != self.static_dir.resolve():
            return self.send_error(HTTPStatus.FORBIDDEN)
        if not target.is_file():
            target = self.static_dir / "index.html"
        body = target.read_bytes()
        mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if mime.startswith("text/") else mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)


def create_server(settings: Settings | None = None) -> RegMapHTTPServer:
    settings = settings or load_settings()
    conn = initialize(settings.db_path, settings.root / "data" / "sample")
    engine = RegMapEngine(
        conn,
        OpenAICompatibleClient(settings.model_base_url, settings.model_api_key, settings.model_name),
    )
    return RegMapHTTPServer(
        (settings.host, settings.port), Handler, engine=engine, static_dir=settings.root / "web"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the RegMap evidence workbench")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()
    settings = load_settings()
    if args.host or args.port:
        settings = Settings(
            root=settings.root,
            db_path=settings.db_path,
            host=args.host or settings.host,
            port=args.port or settings.port,
            model_base_url=settings.model_base_url,
            model_api_key=settings.model_api_key,
            model_name=settings.model_name,
        )
    server = create_server(settings)
    print(f"RegMap is ready: http://{settings.host}:{settings.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

