"""Local-only HTTP server for the Grim Dawn Quest Finder HTML/SVG companion UI.

Runs strictly on 127.0.0.1 (no external network calls, no game memory injection).
"""

from __future__ import annotations

import argparse
import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from wayfinder import APP_DIR, WayfinderService

WEB_DIR = APP_DIR / "web"


def create_handler(service: WayfinderService):
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            # Keep terminal output quiet unless debugging.
            return

        def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path, content_type: str) -> None:
            if not path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "File not found")
                return
            body = path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                self._send_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
                return
            if parsed.path == "/api/state":
                qs = parse_qs(parsed.query)
                character = qs.get("character", [None])[0]
                difficulty = qs.get("difficulty", [None])[0]
                override_area = qs.get("override_area", [None])[0]
                with lock:
                    snap = service.snapshot(
                        character=character,
                        difficulty=difficulty,
                        override_area=override_area,
                    )
                self._send_json(snap)
                return
            if parsed.path == "/api/health":
                self._send_json({"ok": True})
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/settings":
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(min(length, 65536))
                try:
                    patch = json.loads(raw.decode("utf-8"))
                    if not isinstance(patch, dict):
                        raise ValueError("settings payload must be a JSON object")
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                    self._send_json({"ok": False, "error": str(exc)}, HTTPStatus.BAD_REQUEST)
                    return
                allowed = {"character", "difficulty", "font_scale", "region", "always_on_top", "opacity", "theme"}
                clean = {k: v for k, v in patch.items() if k in allowed}
                with lock:
                    updated = service.update_settings(clean)
                self._send_json({"ok": True, "settings": updated})
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description="Cairn Wayfinder — local HTML companion for Grim Dawn")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    service = WayfinderService()
    server = ThreadingHTTPServer((args.host, args.port), create_handler(service))
    url = f"http://{args.host}:{args.port}/"
    print(f"Cairn Wayfinder running locally at {url}")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
