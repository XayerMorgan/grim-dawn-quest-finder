# Grim Dawn Quest Finder — Help & User Guide

## What This App Does

**Grim Dawn Quest Finder** is a lightweight, always-on-top companion window for *Grim Dawn* that helps you figure out **where to go next** for your active quests.

Instead of opening the in-game journal, deciphering lore paragraphs, and cross-referencing the world map, Quest Finder:
1. **Reads your live save files** (`quests.gdd`, `player.gdc`, and `map.dat`) directly from disk—**no memory reading, no DLL injection, and no modification of game files**.
2. **Extracts your active quests** from Grim Dawn's installed quest archives (`Quests.arc`), filtering out completed and unstarted quests.
3. **Calculates the fastest route** from your last saved checkpoint using only the **riftgates your character has actually unlocked** on the current difficulty.
4. **Draws a stylized Cairn road map** with a directional route arrow (dashed curve for riftgate travel, solid gold line for walking) alongside a scannable quest list.

---

## How It Works Under the Hood

| Data Source | What Quest Finder Reads | When It Updates |
|---|---|---|
| `Quests.arc` & `Text_EN.arc` (Game install) | Quest names, area headers, objective text, journal lore, and riftgate display names | Loaded once at startup |
| `quests.gdd` (Character save) | Which quests and sub-tasks are active vs. completed | Polled automatically every **2 seconds** |
| `player.gdc` (Character save) | Which riftgates you have unlocked per difficulty (Normal / Elite / Ultimate) | Polled automatically every **2 seconds** |
| `map.dat` (Character save) | Your last saved checkpoint / region | Written by Grim Dawn when you change areas or save |
| `world.json` & `spawns.json` (App folder) | Lookup tables mapping internal game UIDs to riftgate hubs | Loaded once at startup |

> **Important:** Because Grim Dawn only writes `map.dat` and `quests.gdd` when you change areas, use a riftgate, complete a quest step, or exit to the main menu, your displayed location reflects your **last saved checkpoint**, not real-time coordinates.

---

## Using the App

### Layout
- **Top Header (`WHERE TO GO`):** Shows your active character, difficulty, last saved area, how long ago the save updated, and how many active quests you have.
- **Character & Difficulty Pickers:** Appear automatically when you have multiple characters or multiple difficulties with quest saves.
- **Left Pane (Cairn Map):**
  - **White ring + "You" pin:** Your last saved area.
  - **Gold dots:** Unlocked riftgates.
  - **Dark dots:** Locked riftgates.
  - **Colored quest pins:** Active quest destinations (`TALK`, `FIGHT`, `GO`, `DO`). The selected quest has a larger ring with a white outline.
  - **Dashed gold curve:** Riftgate jump from your current area to the nearest unlocked riftgate.
  - **Solid gold line + arrowhead:** On-foot path to the quest destination.
- **Right Pane (Active Quest Cards):** Grouped by area, with main-story areas sorted to the top. Each card shows:
  - Action tag (`TALK`, `FIGHT`, `GO`, `DO`) and quest name
  - Extracted destination (in bold)
  - Plain-English route instructions
  - Current objective lines

### Controls & Shortcuts
| Action | How to Do It |
|---|---|
| **Select a quest & aim the map arrow** | Click a quest card once, or click its marker on the map |
| **Show / hide full journal lore** | Click the *already-selected* quest card a second time |
| **Manual refresh** | Click **Refresh** (bottom-right) or press `F5` |
| **Keep window above the game** | Toggle **Always on top** (bottom-left) |
| **Scroll the quest list** | Mouse wheel over the right pane, or drag the scrollbar |
| **Command-line diagnostic dump** | Run `python questfinder.py --dump` in a terminal to print all detected characters, unlocked riftgates, and active quests |

---

## Configuration (`settings.json`)

When you close the window, Quest Finder saves your preferences to `settings.json` in the app folder:
- `character` — Last selected character folder
- `difficulty` — Last selected difficulty (`Normal`, `Elite`, or `Ultimate`)
- `always_on_top` — Whether the window stays above Grim Dawn (`true` / `false`)
- `opacity` — Window opacity (`0.0`–`1.0`; note: currently resets to `1.0` on close until the settings fix is applied)
- `geometry` — Last window size and screen position

---

## Known Limitations (Current Version)

- **Base-game map only (Acts 1–4):** While `world.json` and `spawns.json` include data for *Ashes of Malmouth* and *Forgotten Gods*, the map layout and road graph currently only cover the 31 base-game hubs (Devil's Crossing through Necropolis Interior).
- **Some quest destinations don't match automatically:** Certain quests whose objective text doesn't contain an exact riftgate name (e.g., *"Enter the Necropolis"*) may fall back to a generic direction and omit a map pin.
- **Fixed font size & mouse-only cards:** Font scaling and full keyboard navigation are planned improvements (see the UX & Code Analysis report).
- **Default Steam path:** Currently looks for Grim Dawn in `C:\Program Files (x86)\Steam\steamapps\common\Grim Dawn` and saves in Steam Cloud (`userdata`) or `Documents\My Games\Grim Dawn`.

---

## Troubleshooting

- **"No Grim Dawn character save was found."**
  - Verify your saves exist under `C:\Program Files (x86)\Steam\userdata\<id>\219990\remote\save\main` (Steam Cloud) or `Documents\My Games\Grim Dawn\save\main` (local saves).
- **"Could not read the quest save. It may be mid-write."**
  - Grim Dawn was actively saving when Quest Finder polled. Wait 2 seconds or press `F5`.
- **Map says "Last save did not name an area."**
  - You may be in an expansion zone (not yet in the road graph) or haven't triggered a checkpoint save yet. Walk through a riftgate or enter a new area to update `map.dat`.
- **Window appears off-screen:**
  - Delete the `"geometry"` line in `settings.json` and restart the app.
