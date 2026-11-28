"""Standalone Windows desktop app for Grim Dawn Quest Finder.

Uses Windows Edge WebView2 via pywebview with a direct Python <-> JS API bridge.
No web server, no open ports, no game memory injection.
"""

from __future__ import annotations

import threading
from pathlib import Path

import webview

from wayfinder import BUNDLE_DIR, WayfinderService

ALLOWED_SETTINGS = {"character", "difficulty", "font_scale", "region", "always_on_top", "opacity"}


class DesktopApi:
    """Exposed directly to JavaScript as window.pywebview.api.

    All internal references are underscore-prefixed so pywebview never
    introspects or serializes the Window or Lock objects across the bridge.
    """

    def __init__(self, service: WayfinderService) -> None:
        self._service = service
        self._lock = threading.Lock()
        self._window: webview.Window | None = None

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def get_state(
        self,
        character: str | None = None,
        difficulty: str | None = None,
        override_area: str | None = None,
    ) -> dict:
        with self._lock:
            return self._service.snapshot(
                character=character,
                difficulty=difficulty,
                override_area=override_area,
            )

    def save_settings(self, patch: dict) -> dict:
        if not isinstance(patch, dict):
            return {"ok": False}
        clean = {k: v for k, v in patch.items() if k in ALLOWED_SETTINGS}
        with self._lock:
            self._service.update_settings(clean)
        return {"ok": True}

    def set_always_on_top(self, value: bool) -> dict:
        flag = bool(value)
        win = self._window
        if win is not None:
            try:
                win.on_top = flag
            except Exception:
                pass
        return self.save_settings({"always_on_top": flag})


def _load_html() -> str:
    html_path = BUNDLE_DIR / "web" / "index.html"
    if not html_path.is_file():
        html_path = Path(__file__).resolve().parent / "web" / "index.html"
    return html_path.read_text(encoding="utf-8")


def main() -> None:
    service = WayfinderService()
    api = DesktopApi(service)
    settings = service.settings

    width = int(settings.get("win_width", 1120))
    height = int(settings.get("win_height", 740))
    width = max(760, min(2400, width))
    height = max(520, min(1600, height))
    on_top = bool(settings.get("always_on_top", True))

    size_state = {"w": width, "h": height}

    window = webview.create_window(
        title="Grim Dawn Quest Finder",
        html=_load_html(),
        js_api=api,
        width=width,
        height=height,
        min_size=(680, 480),
        background_color="#130e0a",
        on_top=on_top,
        resizable=True,
    )
    api.attach_window(window)

    def on_resized(w: int, h: int) -> None:
        if w >= 680 and h >= 480:
            size_state["w"] = int(w)
            size_state["h"] = int(h)

    def on_closing() -> None:
        try:
            service.update_settings(
                {
                    "win_width": size_state["w"],
                    "win_height": size_state["h"],
                }
            )
        except Exception:
            pass

    window.events.resized += on_resized
    window.events.closing += on_closing
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
