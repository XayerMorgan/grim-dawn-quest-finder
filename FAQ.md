# Frequently Asked Questions (FAQ)

## Safety & Privacy

### Does this inject into Grim Dawn or read game memory?
**No.** Grim Dawn Quest Finder is strictly read-only. It parses your local save files (`quests.gdd`, `player.gdc`, `map.dat`) and installed game text archives (`Quests.arc`, `Text_EN.arc`) from disk. Even the optional **Live OCR** feature only captures a small strip of pixels from the game window header using Windows' built-in OCR—it never attaches to `Grim Dawn.exe`, never injects DLLs, and never reads process RAM.

### Does it send any data over the internet?
**No.** Everything runs 100% locally on your PC with zero telemetry, zero external API calls, and zero open network ports.

### Can this corrupt my save files?
**No.** Save files are only ever opened in read-only mode. The only file Quest Finder writes is its own `settings.json` in the app's folder.

---

## Location & Save-File Behavior

### Why does my location sometimes lag behind after I use a riftgate?
Grim Dawn keeps your active session in memory and does not flush `map.dat` to disk every time you teleport to a town—it writes `map.dat` during periodic autosaves, quest updates, or when you exit to the main menu.

You have two instant ways around this:
1. **Enable `Live OCR` (or click `Scan`):** Press `M` in Grim Dawn to open the Local Map (or cross into a new zone), and Windows OCR automatically updates your current location.
2. **1-click override:** Click any riftgate directly on the map (or select it in the `You: Auto` dropdown). As soon as Grim Dawn writes a fresh save to disk, it automatically switches back to live save tracking.

### How does Live OCR work? Do I need to install Tesseract?
No extra installs needed. It uses **Windows 10/11's built-in WinRT OCR (`Windows.Media.Ocr`)** locally in the background, paired with fuzzy matching against all 54 riftgate hubs and landmarks. **Important:** Grim Dawn's in-game Local Map **must be open (press `M`)** so the zone title bar at the top of the map is visible for OCR to read.

---

## Game Coverage & Paths

### Does it support Ashes of Malmouth and Forgotten Gods?
**Yes.** All 54 riftgate hubs across Base Game (Acts 1–4), *Ashes of Malmouth* (Acts 5–6), and *Forgotten Gods* (Act 7 Korvan Basin) are included, along with dungeons, rogue-like areas, and faction bounty tables.

### Does it work if Grim Dawn is installed on another drive or via GOG?
- **Secondary Steam libraries (`D:\SteamLibrary`, etc.):** Detected automatically via Steam's `libraryfolders.vdf`.
- **GOG or custom install folder:** Add `"game_dir": "D:\\Path\\To\\Grim Dawn"` to `settings.json` next to `GrimDawnQuestFinder.exe`.
- **Cloud vs. Local saves:** Both Steam Cloud (`Steam\userdata\<id>\219990\remote\save\main`) and local saves (`Documents\My Games\Grim Dawn\save\main`) are detected automatically.

### What if I'm in the Crucible?
Quest Finder detects Crucible saves and notes that you are currently in the Crucible while still showing your main-campaign quest routes.

---

## UI & Accessibility

### Can I increase the font size?
**Yes.** Use the **`A−` / `A+`** buttons in the top bar or press `Ctrl +`, `Ctrl −`, and `Ctrl 0` to scale text smoothly from **80% to 200%** with full layout reflow. Your setting is remembered in `settings.json`.

### Can I dock it in a narrow strip next to Grim Dawn?
**Yes.** The window shrinks down to `420px` wide and automatically switches to a stacked layout (map on top, quests below). Click **`Fit`** in the map toolbar to auto-zoom directly onto your current position and active quest route.

### Can I use it with just a keyboard?
**Yes.** Use `↑`/`↓` to step through active quests, `Enter`/`Space` to expand or collapse journal lore, `F5` to refresh, `Ctrl+/-` to resize text, and `?`/`F1` for Help.
