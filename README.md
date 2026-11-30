# Cairn Wayfinder (for Grim Dawn)

> A standalone, zero-injection Windows desktop companion for **Grim Dawn** that turns your active quest log into clear, turn-by-turn riftgate & compass wayfinding directions across **Cairn (Acts 1–6)** and **Korvan Basin (Act 7)**.

[![License: MIT](https://img.shields.io/badge/License-MIT-e4c17a.svg)](LICENSE)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-7cc7f2.svg)](#quick-start-standalone-windows-app)
[![Zero Injection](https://img.shields.io/badge/Game%20Safety-Read--Only%20%7C%20No%20DLL%20Injection-6ad48b.svg)](FAQ.md#does-this-inject-into-grim-dawn-or-read-game-memory)

![Grim Dawn Quest Finder Screenshot](docs/screenshot.jpg)

---

## Why This Exists

Grim Dawn is a masterpiece ARPG, but its quest journal often hides *"where do I actually go next?"* inside multi-paragraph lore—and existing overlays either inject fragile C++ DLLs that break every patch, wrap mods in adware, or only list checkboxes without routing.

**Cairn Wayfinder** solves that cleanly:
- **100% local & read-only:** Reads your save files (`quests.gdd`, `player.gdc`, `map.dat`) and installed quest text (`Quests.arc` / `Text_EN.arc`) directly from disk—never touches `Grim Dawn.exe` memory.
- **No web server, no browser tabs:** Ships as a single double-clickable Windows desktop app (`CairnWayfinder.exe`) powered by Windows' native Edge WebView2 (`pywebview`).

---

## Key Features

- **54-Hub World Graph (Base + Both Expansions):** Full road graph and north-up map coordinates for Base Game (Acts 1–4), *Ashes of Malmouth* (Acts 5–6), and *Forgotten Gods* (Act 7 Korvan Basin), plus dungeons, rogue-like keys, sub-zones, NPCs, and faction bounty tables (**98% non-bounty quest match rate**).
- **Smart Riftgate + Compass Wayfinding:** Compares walking from your current area vs. rifting to any unlocked gate on your current difficulty, giving turn-by-turn legs with 8-point compass bearings and final-leg landmark hints.
- **Zero-Injection Live OCR + 1-Click Override:** Because Grim Dawn doesn't flush `map.dat` on every town portal, you can toggle optional **Live OCR** (built-in Windows WinRT OCR reads the zone name from Grim Dawn's Local Map title bar—**just open the in-game map with `M` for OCR to work**) or **click any riftgate on the map** to reroute in one click.
- **Interactive SVG Map:** Zoom/pan, **`Fit`** button to frame your route, hover tooltips on every riftgate & quest pin, distinct shapes + legend, dashed riftgate arcs vs. solid walk paths, and a narrow side-panel layout (`420px` min width) designed to dock right next to Grim Dawn.
- **Accessible by Design (WCAG 2.2 AA):** Live adjustable font size (`A−` / `A+` or `Ctrl+`/`Ctrl−`/`Ctrl 0`, **80%–200%** with full reflow), complete keyboard navigation (`↑`/`↓`, `Enter`, `F5`, `?`/`F1`), verified high-contrast dark theme, explicit `Journal ▸/▾` toggles, and an **Always on top** window mode.

---

## Quick Start (Standalone Windows App)

1. Download [`dist/CairnWayfinder.exe`](dist/CairnWayfinder.exe) (single-file Windows executable).
2. Double-click to run—no Python installation or web server needed.
3. Dock it next to Grim Dawn (or toggle **Always on top**).

---

## Running from Source

Requires Python 3.10+ on Windows 10/11 (with Edge WebView2, pre-installed on Windows 11):

```powershell
pip install pywebview pillow
python app.py
```

### Developer & Diagnostic Commands
```powershell
# Inspect live save parsing & quest routing in the terminal
python wayfinder.py --dump

# Run the automated unit test suite
python -m unittest discover -s tests -v

# Rebuild the standalone Windows executable
python -m PyInstaller --noconfirm --onefile --windowed --name CairnWayfinder --icon "assets/icon.ico" `
  --add-data "web/index.html;web" --add-data "world.json;." --add-data "spawns.json;." app.py
```

---

## Architecture

| File | Purpose |
|---|---|
| [`app.py`](app.py) | Standalone Windows desktop app (`pywebview` + direct JS API bridge + background OCR loop) |
| [`wayfinder.py`](wayfinder.py) | Save discovery, `Quests.arc` catalog loader, active-quest extractor, and state snapshot service |
| [`world_graph.py`](world_graph.py) | 54-hub Cairn & Korvan road graph, coordinates, landmarks/aliases, BFS router, and compass phrasing |
| [`gd_formats.py`](gd_formats.py) | Pure-Python read-only parsers for `ARC v3`, raw `LZ4` blocks, `QST2`, `quests.gdd`, `player.gdc`, and `map.dat` |
| [`screen_ocr.py`](screen_ocr.py) | Zero-injection local Windows WinRT OCR zone detector |
| [`web/index.html`](web/index.html) | Accessible HTML/CSS/SVG companion interface (font scaling, interactive map, keyboard nav) |
| [`tests/test_wayfinder.py`](tests/test_wayfinder.py) | Unit tests for routing, compass bearings, expansion tags, LZ4, and fuzzy OCR matching |

---

## Documentation
- **[HELP.md](HELP.md)** — Full user guide, map legend, keyboard shortcuts, and troubleshooting.
- **[FAQ.md](FAQ.md)** — Frequently asked questions (safety, save lag, OCR, expansions, GOG/custom paths).

## License
Released under the [MIT License](LICENSE).
