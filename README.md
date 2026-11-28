# Grim Dawn Quest Finder

A standalone Windows desktop companion for **Grim Dawn** that reads your local save files (read-only—no memory reading, no DLL injection) and gives you turn-by-turn riftgate & compass wayfinding directions for your active quests across **Cairn (Acts 1–6)** and **Korvan Basin (Act 7)**.

## Features
- **Zero-injection save reader:** Polls `quests.gdd`, `player.gdc`, and `map.dat` every 2 seconds locally.
- **Full Base + Expansion Routing:** Covers all 54 riftgate hubs across the Base Game, *Ashes of Malmouth*, and *Forgotten Gods*, plus sub-zone/dungeon/bounty-table landmarks.
- **Turn-by-Turn Compass Wayfinding:** Automatically compares walking from your last saved checkpoint vs. opening an unlocked riftgate, with 8-point compass bearings and final-leg hints.
- **Interactive SVG World Map:** Zoom/pan, hover tooltips for every riftgate and quest pin, distinct shapes + legend, dashed riftgate arcs vs. solid walk paths.
- **Accessible by Design (WCAG 2.2 AA):** Live adjustable font size (`A−` / `A+` or `Ctrl+`/`Ctrl−`/`Ctrl 0`, 80%–200%), full keyboard navigation (`↑`/`↓`, `Enter`, `F5`, `?`/`F1`), high-contrast dark theme, and an optional **Always on top** toggle.

## Quick Start (Standalone Windows App)
1. Download or run [`dist/GrimDawnQuestFinder.exe`](dist/GrimDawnQuestFinder.exe).
2. Double-click to launch—no Python install or web server required.

## Running from Source
```powershell
pip install pywebview
python app.py
```

Or run the CLI diagnostic dump:
```powershell
python wayfinder.py --dump
```

Or run the unit tests:
```powershell
python -m unittest discover -s tests -v
```

## Documentation
See [HELP.md](HELP.md) for detailed usage instructions, map symbols, and troubleshooting.

## License
[MIT](LICENSE)
