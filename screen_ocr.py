"""Zero-injection local screen OCR for detecting the active Grim Dawn zone.

Uses Windows' built-in WinRT OCR (Windows.Media.Ocr) + Pillow ImageGrab.
Never reads Grim Dawn memory, never injects DLLs, and never makes network calls.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import difflib
import io
import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageEnhance, ImageGrab, ImageOps

import world_graph as wg

_PS_OCR_SCRIPT = r"""
$ImgPath = $env:GD_OCR_IMG
if (-not $ImgPath -or -not (Test-Path $ImgPath)) { exit 0 }
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($op, $resultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($resultType).Invoke($null, @($op))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) { exit 0 }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
Write-Output $result.Text
"""


def find_grim_dawn_rect() -> tuple[int, int, int, int] | None:
    """Find the visible Grim Dawn game window rectangle (left, top, right, bottom)."""
    if os.name != "nt":
        return None
    user32 = ctypes.windll.user32
    found: list[tuple[int, int, int, int]] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        # Match "Grim Dawn" (exact or starting with Grim Dawn, excluding our own Quest Finder window)
        if title == "Grim Dawn" or (title.startswith("Grim Dawn") and "Quest Finder" not in title):
            rect = ctypes.wintypes.RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                if rect.right - rect.left >= 400 and rect.bottom - rect.top >= 300:
                    found.append((rect.left, rect.top, rect.right, rect.bottom))
                    return False
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found[0] if found else None


def _prepare_ocr_image(img: Image.Image) -> Image.Image:
    """Boost contrast and upscale warm/bright Grim Dawn UI text for WinRT OCR."""
    gray = ImageOps.grayscale(img)
    gray = ImageEnhance.Contrast(gray).enhance(2.4)
    # Invert so bright cream/gold text on dark wood becomes crisp dark text on light background.
    inv = ImageOps.invert(gray)
    if inv.width < 1200:
        inv = inv.resize((inv.width * 2, inv.height * 2), Image.Resampling.LANCZOS)
    return inv


def run_windows_ocr(image: Image.Image) -> str:
    """Run Windows 10/11 built-in WinRT OCR on a PIL Image without showing a console window."""
    if os.name != "nt":
        return ""
    prepared = _prepare_ocr_image(image)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        prepared.save(tmp_path, format="PNG")

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        env = dict(os.environ, GD_OCR_IMG=str(tmp_path))
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                _PS_OCR_SCRIPT,
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=creationflags,
        )
        return (proc.stdout or "").strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def match_ocr_detail(ocr_text: str) -> dict | None:
    """Resolve raw OCR text to {hub, label, xy} so sub-zones like Conflagration display accurately."""
    if not ocr_text or len(ocr_text.strip()) < 4:
        return None
    # 1. Exact hub or landmark match first
    key = wg.normalize_place(ocr_text)
    cleaned = key.replace(",", " ").replace(".", " ").replace(";", " ").replace(":", " ")
    padded = f" {' '.join(cleaned.split())} "
    for landmark, (hub, _note, xy) in wg._LANDMARKS_ORDERED:
        if f" {landmark} " in padded:
            return {"hub": hub, "label": landmark.title(), "xy": list(xy) if xy else None}
    for norm, hub in wg._HUBS_ORDERED:
        if f" {norm} " in padded:
            return {"hub": hub, "label": hub, "xy": None}

    # 2. Fuzzy match per sliding n-gram against BOTH hubs AND landmarks
    norm_text = wg.normalize_place(ocr_text)
    tokens = [t for t in norm_text.replace("|", " ").split() if len(t) >= 2]
    candidates: list[str] = []
    for n in (1, 2, 3, 4):
        for i in range(len(tokens) - n + 1):
            candidates.append(" ".join(tokens[i : i + n]))

    target_map: dict[str, dict] = {
        norm: {"hub": hub, "label": hub, "xy": None} for norm, hub in wg.HUB_BY_NORM.items()
    }
    for lm, (hub, _note, xy) in wg.LANDMARKS.items():
        target_map.setdefault(lm, {"hub": hub, "label": lm.title(), "xy": list(xy) if xy else None})
    all_keys = list(target_map.keys())

    best: dict | None = None
    best_ratio = 0.0
    for cand in candidates:
        if len(cand) < 5:
            continue
        matches = difflib.get_close_matches(cand, all_keys, n=1, cutoff=0.74)
        if matches:
            ratio = difflib.SequenceMatcher(None, cand, matches[0]).ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best = target_map[matches[0]]
    return best


def match_ocr_zone(ocr_text: str) -> str | None:
    """Resolve raw OCR text to a canonical hub name (backwards-compatible helper)."""
    detail = match_ocr_detail(ocr_text)
    return detail["hub"] if detail else None


def _encode_preview(img: Image.Image, max_width: int = 380) -> str:
    """Return a compact base64 data-URI PNG preview of the captured header strip."""
    thumb = img.copy()
    if thumb.width > max_width:
        ratio = max_width / thumb.width
        thumb = thumb.resize((max_width, max(24, int(thumb.height * ratio))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    thumb.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def detect_grim_dawn_zone() -> dict:
    """Capture the top header area of the Grim Dawn window and OCR the current zone name."""
    rect = find_grim_dawn_rect()
    if rect is None:
        return {
            "found": False,
            "zone": None,
            "raw": "",
            "preview": "",
            "reason": "Grim Dawn window not visible",
        }
    left, top, right, bottom = rect
    w = right - left
    h = bottom - top
    # Capture top header band across the game window (covers both centered & left-aligned Local Map headers).
    crop_box = (
        left + int(w * 0.04),
        top + int(h * 0.02),
        left + int(w * 0.96),
        top + int(h * 0.22),
    )
    try:
        shot = ImageGrab.grab(bbox=crop_box, all_screens=True)
    except Exception as exc:
        return {
            "found": False,
            "zone": None,
            "raw": "",
            "preview": "",
            "reason": f"Capture failed: {exc}",
        }

    preview = _encode_preview(shot)
    raw = run_windows_ocr(shot)
    detail = match_ocr_detail(raw)
    return {
        "found": detail is not None,
        "zone": detail["hub"] if detail else None,
        "label": detail["label"] if detail else None,
        "xy": detail["xy"] if detail else None,
        "raw": raw,
        "preview": preview,
        "reason": "" if detail else "No zone name matched in header (press M to open Local Map)",
    }
