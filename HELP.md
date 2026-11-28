# Grim Dawn Quest Finder — Help & User Guide

## What This App Does

**Grim Dawn Quest Finder** is a standalone, always-on-top Windows desktop companion for *Grim Dawn* that tells you **where to go next** for your active quests—without injecting DLLs, reading game memory, or modifying game files.

It combines:
1. **Read-only live save parsing** (`quests.gdd`, `player.gdc`, `map.dat`, and installed `Quests.arc` / `Text_EN.arc` archives) polled every **2 seconds**.
2. **Full Base + Expansion Wayfinding** across all **54 riftgate hubs** (Base Game Acts 1–4, *Ashes of Malmouth* Acts 5–6, and *Forgotten Gods* Act 7 Korvan Basin) plus dungeons, sub-zones, NPCs, and bounty tables.
3. **Turn-by-turn compass directions** comparing walking from your current area vs. opening an unlocked riftgate, with 8-point compass bearings and final-leg hints.
4. **Zero-injection Live OCR zone detection** (optional) using Windows' built-in WinRT OCR, plus **1-click manual location override** when Grim Dawn hasn't written a fresh save yet.

---

## Layout & Map Symbols

- **Top Bar:** Character & difficulty pickers (shown automatically when multiple exist), live status indicator, **Font Size (`A−` / `A+`)**, **Always on top** toggle, **Refresh**, and **Help**.
- **Map Toolbar:**
  - **Region Tabs:** Switch between **Cairn (Acts 1–6)** and **Korvan Basin (Act 7)** (switches automatically when you select a quest in the other region).
  - **Location Selector (`You: Auto (...)`):** Shows your last saved area or lets you pick your current zone manually.
  - **`Live OCR` / `Scan`:** Uses local Windows OCR to read the active zone name from Grim Dawn's Local Map title bar. **Important: Your in-game Local Map must be open (press `M`) for OCR to detect your zone.**
  - **`Fit` / `−` / `Reset` / `+`:** Auto-frames your position + the selected quest route, or zooms/pans freely with mouse drag & wheel.
- **Interactive SVG Map:**
  - **White ring + `YOU` pin:** Your current location (from save file, `OCR`, or `manual` override).
  - **Gold diamond:** Unlocked riftgate (hover for name; click to set as your current location).
  - **Hollow circle:** Locked riftgate.
  - **Colored quest pins:** Active quest destinations (`TALK` teal, `FIGHT` coral, `GO` gold, `DO` lavender).
  - **Dashed blue arc:** Riftgate jump from your current location to the nearest unlocked gate.
  - **Solid gold line + arrows:** On-foot path along Cairn/Korvan roads.
  - **Dotted gold spur:** Final leg to a non-riftgate landmark or dungeon (e.g., *Conflagration*, *Steps of Torment*).
- **Route Banner & Quest List:** Displays turn-by-turn compass pills below the map and scannable quest cards on the right (or stacked below in narrow side-panel mode), sorted with main-story areas first.

---

## Controls & Keyboard Shortcuts

| Action | How to Do It |
|---|---|
| **Select a quest & aim route** | Click a quest card, click its map pin, or press `↑` / `↓` |
| **Expand / collapse journal lore** | Click **`Journal ▸` / `Journal ▾`**, or press `Enter` / `Space` on the selected card |
| **Adjust font size (80%–200%)** | Click **`A−` / `A+`** or press `Ctrl +` / `Ctrl −` / `Ctrl 0` |
| **Set current location manually** | Click any riftgate on the map, or choose from the **`You: Auto`** dropdown |
| **Detect zone via Live OCR** | Toggle **`Live OCR`** or click **`Scan`** (open Local Map with `M` in-game for instant detection) |
| **Frame current route** | Click **`Fit`** (or drag/scroll to pan & zoom; **`Reset`** restores full view) |
| **Refresh saves now** | Click **`Refresh`** or press `F5` |
| **Open Help** | Click **`Help`** or press `?` / `F1` |
| **CLI diagnostic dump** | Run `python wayfinder.py --dump` in a terminal |

---

## Settings (`settings.json`)

Preferences are saved automatically to `settings.json` in the same folder as `GrimDawnQuestFinder.exe` (or `app.py`):
- `character`, `difficulty` — Last selected character and difficulty
- `font_scale` — Text scale (`0.8`–`2.0`)
- `always_on_top` — Keep window above Grim Dawn (`true` / `false`)
- `live_ocr` — Enable/disable background Windows OCR zone scanning
- `region` — Last viewed map region (`cairn` or `korvan`)
- `win_width`, `win_height` — Last window size

---

## Troubleshooting

- **My location still shows an older town after I used a riftgate.**
  - Grim Dawn keeps your active session in RAM and only writes `map.dat` on periodic autosaves, quest updates, or exiting to the main menu. Use **Live OCR** (press `M` in-game) or **click your current riftgate on the map** for an instant 1-click override—it automatically returns to save tracking as soon as Grim Dawn saves.
- **"No Grim Dawn character save was found."**
  - Confirm saves exist in Steam Cloud (`C:\Program Files (x86)\Steam\userdata\<id>\219990\remote\save\main`) or local Documents (`Documents\My Games\Grim Dawn\save\main`).
- **Grim Dawn is installed on another drive (e.g., `D:\SteamLibrary`).**
  - Quest Finder checks `libraryfolders.vdf` automatically. For non-Steam/GOG installs, add `"game_dir": "D:\\Games\\Grim Dawn"` to `settings.json`.
- **Live OCR says "No zone name visible in game header."**
  - Make sure Grim Dawn is visible (not minimized) and press `M` to open the in-game Local Map, or wait until you cross into a new zone so the area name appears in the top header.
