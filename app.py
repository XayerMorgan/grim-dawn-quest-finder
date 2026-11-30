"""Standalone Windows desktop app for Grim Dawn Quest Finder.

Uses Windows Edge WebView2 via pywebview with a direct Python <-> JS API bridge.
Includes optional zero-injection Windows WinRT OCR live zone detection.
No web server, no open ports, no game memory injection.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import webview

from screen_ocr import detect_grim_dawn_zone
from wayfinder import BUNDLE_DIR, WayfinderService

ALLOWED_SETTINGS = {
    "character",
    "difficulty",
    "font_scale",
    "region",
    "always_on_top",
    "opacity",
    "live_ocr",
    "theme",
}


class DesktopApi:
    """Exposed directly to JavaScript as window.pywebview.api.

    All internal references are underscore-prefixed so pywebview never
    introspects or serializes the Window or Lock objects across the bridge.
    """

    def __init__(self, service: WayfinderService) -> None:
        self._service = service
        self._lock = threading.Lock()
        self._window: webview.Window | None = None
        self._ocr_enabled = bool(service.settings.get("live_ocr", False))
        self._ocr_zone: str | None = None
        self._ocr_label: str | None = None
        self._ocr_xy: list[float] | None = None
        self._ocr_raw: str = ""
        self._ocr_preview: str = ""
        self._ocr_last_msg: str = ""
        self._stop_event = threading.Event()
        self._ocr_thread = threading.Thread(target=self._ocr_loop, daemon=True)
        self._ocr_thread.start()

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def stop(self) -> None:
        self._stop_event.set()

    def _apply_ocr_result(self, res: dict) -> None:
        with self._lock:
            if res.get("preview"):
                self._ocr_preview = res["preview"]
            self._ocr_raw = res.get("raw") or ""
            if res.get("found") and res.get("zone"):
                self._ocr_zone = res["zone"]
                self._ocr_label = res.get("label") or res["zone"]
                self._ocr_xy = res.get("xy")
                self._ocr_last_msg = f"Matched: {self._ocr_label}"
            elif res.get("reason"):
                self._ocr_last_msg = res["reason"]

    def _ocr_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._ocr_enabled:
                self._apply_ocr_result(detect_grim_dawn_zone())
            self._stop_event.wait(3.5)

    def get_state(
        self,
        character: str | None = None,
        difficulty: str | None = None,
        override_area: str | None = None,
    ) -> dict:
        with self._lock:
            effective_override = override_area
            used_ocr = False
            if not effective_override and self._ocr_enabled and self._ocr_zone:
                effective_override = self._ocr_zone
                used_ocr = True
            snap = self._service.snapshot(
                character=character,
                difficulty=difficulty,
                override_area=effective_override,
            )
            if used_ocr and snap.get("ok") and snap.get("where"):
                snap["where"]["source"] = "ocr"
                snap["where"]["overridden"] = True
                if self._ocr_label:
                    snap["where"]["display_area"] = self._ocr_label
                if self._ocr_xy:
                    snap["where"]["xy"] = self._ocr_xy
                # If already inside the exact quest sub-zone (e.g. Conflagration), update route text
                sub = (self._ocr_label or "").strip().lower()
                if sub:
                    for step in snap.get("steps", []):
                        plan = step.get("plan") or {}
                        target_lbl = (step.get("place") or plan.get("label") or "").strip().lower()
                        if target_lbl and target_lbl == sub:
                            note = plan.get("note") or ""
                            step["route"] = f"You are already in {self._ocr_label}." + (f" {note}" if note else "")
                            plan["at_subzone"] = True
            snap["ocr"] = {
                "enabled": self._ocr_enabled,
                "zone": self._ocr_label or self._ocr_zone,
                "hub": self._ocr_zone,
                "raw": self._ocr_raw,
                "preview": self._ocr_preview,
                "message": self._ocr_last_msg,
            }
            return snap

    def scan_screen_now(self) -> dict:
        res = detect_grim_dawn_zone()
        self._apply_ocr_result(res)
        return res

    def set_live_ocr(self, enabled: bool) -> dict:
        flag = bool(enabled)
        with self._lock:
            self._ocr_enabled = flag
            if not flag:
                self._ocr_zone = None
                self._ocr_label = None
                self._ocr_xy = None
                self._ocr_raw = ""
                self._ocr_preview = ""
                self._ocr_last_msg = ""
        return self.save_settings({"live_ocr": flag})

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
    width = max(420, min(2400, width))
    height = max(480, min(1600, height))
    on_top = bool(settings.get("always_on_top", True))

    size_state = {"w": width, "h": height}

    window = webview.create_window(
        title="Cairn Wayfinder — for Grim Dawn",
        html=_load_html(),
        js_api=api,
        width=width,
        height=height,
        min_size=(420, 480),
        background_color="#130e0a",
        on_top=on_top,
        resizable=True,
    )
    api.attach_window(window)

    def on_resized(w: int, h: int) -> None:
        if w >= 420 and h >= 480:
            size_state["w"] = int(w)
            size_state["h"] = int(h)

    def on_closing() -> None:
        api.stop()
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
