"""Grim Dawn Quest Finder — save discovery, quest parsing, and live state snapshots."""

from __future__ import annotations

import json
import re
import struct
import sys
import time
from pathlib import Path

from gd_formats import (
    clean_text,
    load_arc,
    parse_gdd,
    qst_strings,
    spawn_uid,
    unlocked_gate_uids,
)
from world_graph import (
    GRAPH,
    HUB_REGION,
    MAP_POS,
    ROAD,
    destination_for,
    resolve_hub,
    route_plan,
    route_text,
)

if getattr(sys, "frozen", False):
    # PyInstaller bundle: read-only data lives in _MEIPASS, writable settings next to the .exe
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    APP_DIR = Path(sys.executable).resolve().parent
else:
    BUNDLE_DIR = Path(__file__).resolve().parent
    APP_DIR = BUNDLE_DIR

SETTINGS_PATH = APP_DIR / "settings.json"
DEFAULT_GAME_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Grim Dawn")
DEFAULT_STEAM_USERDATA = Path(r"C:\Program Files (x86)\Steam\userdata")
APP_ID = "219990"
DIFF_INDEX = {"Normal": 0, "Elite": 1, "Ultimate": 2}

AT_RE = re.compile(
    r"\b(?:outside of|inside of|inside|into|near|at|in)\s+"
    r"((?:the |a )?[A-Z0-9][^.,;\n]{2,46})"
)
TO_RE = re.compile(
    r"\b(?:north|south|east|west|northeast|northwest|southeast|southwest)\s+to\s+"
    r"((?:the )?[A-Z0-9][^.,;\n]{2,46})"
)

IMPERATIVES = (
    "speak", "talk", "return", "report", "find", "slay", "kill", "destroy",
    "recover", "acquire", "bring", "go ", "travel", "enter", "access",
    "collect", "secure", "claim", "tell", "inform", "take ", "deliver",
    "rescue", "clear", "defeat", "use ", "activate", "open ", "place",
    "give ", "meet", "head ", "reach", "locate", "search", "explore",
    "confront", "free ", "save ", "help ", "repair", "craft", "turn ",
    "escort", "protect", "investigate", "stop ", "prevent", "light ",
    "ask ", "seek", "hunt", "retrieve", "obtain", "gather", "defend",
    "follow", "visit", "close ", "read ", "listen", "choose", "pick ",
    "grab", "loot", "buy ", "purchase", "sell ", "hand ", "show ",
    "present", "offer", "lead ", "guide", "wait ", "survive", "guard",
    "capture", "release", "awaken", "disrupt", "disable", "sabotage",
    "burn", "ring ", "blow ", "plant", "set ", "remove", "purge",
    "cleanse", "seal ", "unseal", "unlock", "lock ", "descend", "ascend",
    "climb", "cross ", "infiltrate", "assassinate", "eliminate", "wipe",
    "cut ", "break ", "smash", "shatter", "keep ", "leave ", "abandon",
    "spare", "side ",
)


def load_settings() -> dict:
    if SETTINGS_PATH.is_file():
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def save_settings(settings: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def find_game_dir(settings: dict | None = None) -> Path:
    """Locate Grim Dawn install directory (custom setting, default Steam, or Steam libraryfolders.vdf)."""
    if settings and settings.get("game_dir"):
        custom = Path(str(settings["game_dir"]))
        if custom.is_dir():
            return custom
    if DEFAULT_GAME_DIR.is_dir():
        return DEFAULT_GAME_DIR
    vdf = Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
    if vdf.is_file():
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for match in re.finditer(r'"path"\s+"([^"]+)"', text):
                lib = Path(match.group(1).replace("\\\\", "\\"))
                candidate = lib / "steamapps" / "common" / "Grim Dawn"
                if candidate.is_dir():
                    return candidate
        except OSError:
            pass
    return DEFAULT_GAME_DIR


def quest_archives(game_dir: Path | None = None) -> list[Path]:
    game_dir = game_dir or find_game_dir()
    found: list[Path] = []
    if not game_dir.is_dir():
        return found
    preferred = [
        game_dir / "resources" / "Quests.arc",
        game_dir / "gdx1" / "resources" / "Quests.arc",
        game_dir / "gdx2" / "resources" / "Quests.arc",
        game_dir / "gdx3" / "resources" / "Quests.arc",
    ]
    seen: set[Path] = set()
    for path in preferred:
        if path.is_file():
            found.append(path)
            seen.add(path.resolve())
    for path in game_dir.rglob("Quests.arc"):
        resolved = path.resolve()
        if resolved not in seen and "mods" not in {part.lower() for part in path.parts}:
            found.append(path)
            seen.add(resolved)
    return found


def is_lore(text: str) -> bool:
    body = text.strip()
    if not body:
        return False
    if "{^" in body:
        return True
    lowered = body.lower()
    if any(lowered.startswith(verb) for verb in IMPERATIVES):
        return False
    return len(body) > 80 or ". " in body


def _next_text(strings: list[str], index: int) -> int:
    while index < len(strings) and strings[index].strip() == "":
        index += 1
    return index


def group_tasks(strings: list[str]) -> list[dict]:
    """Split QST2 journal strings into task dicts."""
    tasks = []
    count = len(strings)
    index = _next_text(strings, 2)
    while index < count:
        title = strings[index].strip()
        follow = _next_text(strings, index + 1)
        if follow < count and is_lore(strings[follow]) and not is_lore(title):
            description = strings[follow].strip()
            cursor = follow + 1
        else:
            description = ""
            cursor = index + 1
        objectives = []
        while True:
            nxt = _next_text(strings, cursor)
            if nxt >= count:
                cursor = count
                break
            after = _next_text(strings, nxt + 1)
            if after < count and is_lore(strings[after]) and not is_lore(strings[nxt]):
                cursor = nxt
                break
            objectives.append(strings[nxt].strip())
            cursor = nxt + 1
        tasks.append({"title": title, "description": description, "objectives": objectives})
        index = cursor
    return tasks


def load_catalog(game_dir: Path | None = None) -> dict[int, dict]:
    catalog: dict[int, dict] = {}
    for archive in quest_archives(game_dir):
        for name, blob in load_arc(archive).items():
            if not name.lower().endswith(".qst") or blob[:4] != b"QST2" or len(blob) < 16:
                continue
            quest_id = struct.unpack_from("<I", blob, 12)[0]
            strings = qst_strings(blob)
            area = clean_text(strings[0]) if strings else ""
            quest = clean_text(strings[1]) if len(strings) > 1 else name
            catalog[quest_id] = {
                "area": area or "Unknown",
                "name": quest or f"Quest {quest_id:#x}",
                "tasks": group_tasks(strings),
                "file": name.replace("\\", "/"),
            }
    return catalog


def load_world() -> dict:
    path = APP_DIR / "world.json"
    if not path.is_file():
        path = BUNDLE_DIR / "world.json"
    empty = {"gates": {}}
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    return {
        "gates": {str(key).lower(): str(value) for key, value in data.get("gates", {}).items()},
    }


def load_spawns() -> dict[str, str]:
    path = APP_DIR / "spawns.json"
    if not path.is_file():
        path = BUNDLE_DIR / "spawns.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key).lower(): str(value) for key, value in data.items()}


def load_rift_names(game_dir: Path | None = None) -> dict[str, str]:
    game_dir = game_dir or find_game_dir()
    names: dict[str, str] = {}
    if not game_dir.is_dir():
        return names
    relatives = (
        "resources/Text_EN.arc",
        "gdx1/resources/Text_EN.arc",
        "gdx2/resources/Text_EN.arc",
        "gdx3/resources/Text_EN.arc",
    )
    for relative in relatives:
        path = game_dir / relative
        if not path.is_file():
            continue
        try:
            files = load_arc(path)
        except (OSError, ValueError, EOFError):
            continue
        for blob in files.values():
            for line in blob.decode("utf-8", "replace").splitlines():
                if "=" not in line or line.startswith("#") or line.startswith("//"):
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                if "rift" not in key.lower():
                    continue
                label = clean_text(value).replace("\u2019", "'").replace("\u2018", "'")
                if label.lower().endswith(" rift"):
                    label = label[:-5].strip()
                if label:
                    names[key] = label
    if "tagRiftPlaintsofStrife" in names and "tagRiftPlainsofStrife" not in names:
        names["tagRiftPlainsofStrife"] = names["tagRiftPlaintsofStrife"]
    return names


def find_save_roots(settings: dict | None = None) -> list[Path]:
    roots: list[Path] = []
    if settings and settings.get("save_dir"):
        custom = Path(str(settings["save_dir"]))
        if custom.is_dir():
            roots.append(custom)
    if DEFAULT_STEAM_USERDATA.is_dir():
        for user_dir in DEFAULT_STEAM_USERDATA.iterdir():
            path = user_dir / APP_ID / "remote" / "save" / "main"
            if path.is_dir():
                roots.append(path)
    documents = Path.home() / "OneDrive" / "Documents" / "My Games" / "Grim Dawn" / "save" / "main"
    local_docs = Path.home() / "Documents" / "My Games" / "Grim Dawn" / "save" / "main"
    for path in (documents, local_docs):
        if path.is_dir():
            roots.append(path)
    return roots


def characters(roots: list[Path]) -> list[tuple[str, Path]]:
    found: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for root in roots:
        for folder in sorted(root.iterdir() if root.is_dir() else [], key=lambda item: item.name.lower()):
            world = folder / "levels_world001.map"
            if not world.is_dir():
                continue
            key = str(folder.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            found.append((folder.name, folder))
    return found


def difficulties(character_dir: Path) -> list[str]:
    world = character_dir / "levels_world001.map"
    return [name for name in ("Normal", "Elite", "Ultimate") if (world / name / "quests.gdd").is_file()]


def quest_file(character_dir: Path, difficulty: str) -> Path:
    return character_dir / "levels_world001.map" / difficulty / "quests.gdd"


def display_name(folder_name: str) -> str:
    return folder_name[1:] if folder_name.startswith("_") else folder_name


def is_main(file_name: str) -> bool:
    leaf = file_name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return leaf.startswith("mq_")


def kind_of(text: str) -> str:
    lowered = text.lower()
    if any(lowered.startswith(v) for v in ("speak", "talk", "tell", "report", "return", "inform", "meet", "ask")):
        return "TALK"
    if any(lowered.startswith(v) for v in ("slay", "kill", "destroy", "defeat", "clear", "fight")):
        return "FIGHT"
    if any(
        lowered.startswith(v)
        for v in (
            "find", "go", "travel", "enter", "recover", "collect", "search",
            "locate", "reach", "head", "secure", "claim", "access",
        )
    ):
        return "GO"
    return "DO"


def _clean_place(place: str) -> str:
    place = " ".join(place.split())
    for ending in (" where", " and", " with", " so", " then"):
        if place.lower().endswith(ending):
            place = place[: -len(ending)]
    place = place.strip(" -")
    if place.lower().startswith("the "):
        place = place[4:]
    return place


def find_place(objectives: list[str], description: str, area: str) -> str:
    for line in objectives:
        match = AT_RE.search(line)
        if match:
            return _clean_place(match.group(1))
    for pattern in (AT_RE, TO_RE):
        match = pattern.search(description)
        if match:
            place = _clean_place(match.group(1))
            if place.lower().strip() != area.lower().strip():
                return place
    return ""


def _instruction_lines(task: dict) -> list[str]:
    lines = [clean_text(line) for line in task["objectives"]]
    lines = [line for line in lines if line]
    if lines:
        return lines
    title = clean_text(task["title"])
    return [title] if title else []


def active_steps(catalog: dict[int, dict], quests: list[dict]) -> list[dict]:
    steps = []
    for quest in quests:
        tasks = quest["tasks"]
        if not tasks:
            continue
        done = all(task["state"] == 3 for task in tasks)
        started = any(task["state"] in (2, 3) for task in tasks)
        if done or not started:
            continue
        info = catalog.get(quest["id"])
        if info is None:
            steps.append(
                {
                    "id": quest["id"],
                    "area": "Unlisted quest",
                    "name": f"Quest {quest['id']:#010x}",
                    "place": "",
                    "lines": ["This quest is active, but its text is not in the installed quest files."],
                    "detail": "",
                    "kind": "DO",
                    "main": False,
                    "aligned": True,
                }
            )
            continue
        grouped = info["tasks"]
        aligned = len(grouped) == len(tasks)
        completed_lines: list[str] = []
        done_count = sum(1 for task in tasks if task["state"] == 3)
        if aligned:
            for index, task in enumerate(tasks):
                if task["state"] == 3:
                    completed_lines.extend(_instruction_lines(grouped[index]))
            current = [grouped[index] for index, task in enumerate(tasks) if task["state"] == 2]
            if not current:
                current = [grouped[index] for index, task in enumerate(tasks) if task["state"] != 3]
        else:
            current = grouped
        lines: list[str] = []
        detail = ""
        for task in current:
            lines.extend(_instruction_lines(task))
            if not detail and task["description"]:
                detail = clean_text(task["description"])
        if not lines:
            lines = [info["name"]]
        unique: list[str] = []
        seen: set[str] = set()
        for line in lines:
            key = line.lower()
            if key not in seen:
                seen.add(key)
                unique.append(line)
        checklist: list[dict] = []
        seen_done: set[str] = set()
        for line in completed_lines:
            key = line.lower()
            if key not in seen_done and key not in seen:
                seen_done.add(key)
                checklist.append({"text": line, "done": True})
        for line in unique:
            checklist.append({"text": line, "done": False})
        steps.append(
            {
                "id": quest["id"],
                "area": info["area"] or "Unknown",
                "name": info["name"],
                "place": find_place(unique, detail, info["area"]),
                "lines": unique,
                "checklist": checklist,
                "progress": {"done": done_count, "total": len(tasks)} if aligned else None,
                "detail": detail,
                "kind": kind_of(unique[0]),
                "main": is_main(info["file"]),
                "aligned": aligned,
            }
        )
    main_areas = {step["area"] for step in steps if step["main"]}
    steps.sort(
        key=lambda step: (
            step["area"] not in main_areas,
            step["area"].lower(),
            not step["main"],
            step["name"].lower(),
        )
    )
    return steps


def age_text(path: Path) -> str:
    age = max(0, time.time() - path.stat().st_mtime)
    if age < 90:
        return "saved just now"
    if age < 3600:
        minutes = int(age // 60)
        return f"saved {minutes} min ago"
    if age < 86400:
        hours = int(age // 3600)
        unit = "hour" if hours == 1 else "hours"
        return f"saved {hours} {unit} ago"
    days = int(age // 86400)
    unit = "day" if days == 1 else "days"
    return f"saved {days} {unit} ago"


def world_fows(character_dir: Path, difficulty: str) -> list[tuple[str, Path]]:
    rows = []
    try:
        children = list(character_dir.iterdir())
    except OSError:
        return rows
    for child in children:
        if not child.is_dir():
            continue
        path = child / difficulty / "map.fow"
        if path.is_file():
            rows.append((child.name, path))
    return rows


def newest_file(rows: list[tuple[str, Path]]) -> tuple[str, Path] | None:
    best = None
    best_mtime = -1
    for name, path in rows:
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            continue
        if mtime > best_mtime:
            best_mtime = mtime
            best = (name, path)
    return best


def watch_stamp(character_dir: Path, difficulty: str) -> tuple:
    bits = []
    for path in (quest_file(character_dir, difficulty), character_dir / "player.gdc"):
        try:
            stat = path.stat()
        except OSError:
            bits.append((str(path), 0, 0))
            continue
        bits.append((str(path), stat.st_mtime_ns, stat.st_size))
    for _name, path in world_fows(character_dir, difficulty):
        for watched in (path, path.with_name("map.dat")):
            try:
                stat = watched.stat()
            except OSError:
                continue
            bits.append((str(watched), stat.st_mtime_ns, stat.st_size))
    return tuple(bits)


def read_where(
    character_dir: Path,
    difficulty: str,
    world: dict,
    names: dict[str, str],
    spawns: dict[str, str],
) -> dict:
    """Read unlocked riftgates and last saved checkpoint hub."""
    unlocked: set[str] = set()
    warnings: list[str] = []
    player = character_dir / "player.gdc"
    try:
        groups = unlocked_gate_uids(player)
        index = DIFF_INDEX.get(difficulty, 0)
        gates = world.get("gates", {})
        for uid in groups[index]:
            hub = resolve_hub(gates.get(uid.lower(), ""), names)
            if hub:
                unlocked.add(hub)
    except (OSError, ValueError, EOFError, IndexError) as exc:
        warnings.append(f"Could not read unlocked riftgates: {exc}")

    area = None
    known = False
    crucible = False
    try:
        rows = []
        for world_name, fow in world_fows(character_dir, difficulty):
            dat = fow.with_name("map.dat")
            if dat.is_file():
                rows.append((world_name, dat))
        newest = newest_file(rows)
        if newest is not None:
            world_name, path = newest
            if world_name.lower() != "levels_world001.map":
                crucible = True
            else:
                uid = spawn_uid(path.read_bytes()).lower()
                if uid:
                    hub = resolve_hub(spawns.get(uid, ""), names)
                    if hub:
                        area = hub
                        known = True
    except (OSError, ValueError) as exc:
        warnings.append(f"Could not read last checkpoint: {exc}")

    return {
        "area": area,
        "region": HUB_REGION.get(area or "", "cairn"),
        "known": known,
        "crucible": crucible,
        "unlocked": unlocked,
        "warnings": warnings,
    }


class WayfinderService:
    """Caches static game data and builds live JSON-ready snapshots for the UI."""

    def __init__(self) -> None:
        self.settings = load_settings()
        self.game_dir = find_game_dir(self.settings)
        self.catalog = load_catalog(self.game_dir)
        self.world = load_world()
        self.spawns = load_spawns()
        self.rift_names = load_rift_names(self.game_dir)
        self.roots = find_save_roots(self.settings)
        self.character_rows = characters(self.roots)

    def refresh_characters(self) -> None:
        self.roots = find_save_roots(self.settings)
        self.character_rows = characters(self.roots)

    def update_settings(self, patch: dict) -> dict:
        self.settings.update(patch)
        try:
            save_settings(self.settings)
        except OSError:
            pass
        return self.settings

    def _resolve_character(self, folder_name: str | None) -> tuple[str, Path] | None:
        if not self.character_rows:
            return None
        if folder_name:
            for name, path in self.character_rows:
                if name == folder_name or display_name(name) == folder_name:
                    return name, path
        saved = self.settings.get("character")
        if saved:
            for name, path in self.character_rows:
                if name == saved or display_name(name) == saved:
                    return name, path
        return self.character_rows[0]

    def snapshot(
        self,
        character: str | None = None,
        difficulty: str | None = None,
        override_area: str | None = None,
    ) -> dict:
        """Return complete state payload for the HTML/SVG companion UI."""
        self.refresh_characters()
        char_list = [
            {
                "folder": name,
                "name": display_name(name),
                "difficulties": difficulties(path),
            }
            for name, path in self.character_rows
        ]
        chosen = self._resolve_character(character)
        map_meta = {
            "hubs": {
                name: {"x": xy[0], "y": xy[1], "region": HUB_REGION.get(name, "cairn")}
                for name, xy in MAP_POS.items()
            },
            "roads": [
                {"from": a, "to": b, "region": HUB_REGION.get(a, "cairn")}
                for a, b in ROAD
                if a in MAP_POS and b in MAP_POS
            ],
        }
        if chosen is None:
            searched = [
                str(DEFAULT_STEAM_USERDATA / "<steam_id>" / APP_ID / "remote" / "save" / "main"),
                str(Path.home() / "Documents" / "My Games" / "Grim Dawn" / "save" / "main"),
                str(Path.home() / "OneDrive" / "Documents" / "My Games" / "Grim Dawn" / "save" / "main"),
            ]
            if self.settings.get("save_dir"):
                searched.insert(0, str(self.settings["save_dir"]))
            return {
                "ok": False,
                "error": "No Grim Dawn character save was found.",
                "searched_roots": searched,
                "characters": [],
                "character": None,
                "difficulty": None,
                "where": {"area": None, "region": "cairn", "known": False, "crucible": False, "unlocked": []},
                "steps": [],
                "saved_age": "",
                "map": map_meta,
                "settings": self.settings,
            }

        folder_name, folder = chosen
        diffs = difficulties(folder)
        if not diffs:
            return {
                "ok": False,
                "error": "No quest save file found for this character yet.",
                "characters": char_list,
                "character": {"folder": folder_name, "name": display_name(folder_name), "difficulties": []},
                "difficulty": None,
                "where": {"area": None, "region": "cairn", "known": False, "crucible": False, "unlocked": []},
                "steps": [],
                "saved_age": "",
                "map": map_meta,
                "settings": self.settings,
            }

        chosen_diff = difficulty if difficulty in diffs else self.settings.get("difficulty")
        if chosen_diff not in diffs:
            chosen_diff = diffs[0]

        qpath = quest_file(folder, chosen_diff)
        try:
            quests = parse_gdd(qpath)
        except (OSError, ValueError, EOFError) as exc:
            return {
                "ok": False,
                "error": f"Could not read quests.gdd (may be mid-write): {exc}",
                "characters": char_list,
                "character": {"folder": folder_name, "name": display_name(folder_name), "difficulties": diffs},
                "difficulty": chosen_diff,
                "where": {"area": None, "region": "cairn", "known": False, "crucible": False, "unlocked": []},
                "steps": [],
                "saved_age": "",
                "map": map_meta,
                "settings": self.settings,
            }

        where = read_where(folder, chosen_diff, self.world, self.rift_names, self.spawns)
        saved_area = where["area"]
        overridden = False
        source = "save" if where["known"] else "unknown"
        if override_area and override_area in MAP_POS:
            where["area"] = override_area
            where["region"] = HUB_REGION.get(override_area, "cairn")
            where["known"] = True
            where["crucible"] = False
            overridden = True
            source = "manual"
        steps = active_steps(self.catalog, quests)
        for step in steps:
            if not step["place"]:
                goal, _note, _label, _xy = destination_for(step)
                if goal:
                    step["place"] = goal
            step["plan"] = route_plan(step, where)
            step["route"] = route_text(step, where)

        return {
            "ok": True,
            "error": None,
            "characters": char_list,
            "character": {"folder": folder_name, "name": display_name(folder_name), "difficulties": diffs},
            "difficulty": chosen_diff,
            "where": {
                "area": where["area"],
                "saved_area": saved_area,
                "overridden": overridden,
                "source": source,
                "region": where["region"],
                "known": where["known"],
                "crucible": where["crucible"],
                "unlocked": sorted(where["unlocked"]),
                "warnings": where["warnings"],
            },
            "steps": steps,
            "saved_age": age_text(qpath),
            "stamp": hash(watch_stamp(folder, chosen_diff)),
            "map": map_meta,
            "settings": self.settings,
        }


def dump() -> int:
    svc = WayfinderService()
    print(f"catalog={len(svc.catalog)} archives={len(quest_archives(svc.game_dir))} rift_names={len(svc.rift_names)}")
    if not svc.character_rows:
        print("no characters found")
        return 1
    for folder_name, folder in svc.character_rows:
        for diff in difficulties(folder):
            snap = svc.snapshot(folder_name, diff)
            where = snap["where"]
            area = "Crucible" if where["crucible"] else (where["area"] or "unknown")
            print(
                f"\n{display_name(folder_name)} / {diff} / {area} / "
                f"known={where['known']} / gates={len(where['unlocked'])} / "
                f"{len(snap['steps'])} active / {snap['saved_age']}"
            )
            print("  unlocked:", ", ".join(where["unlocked"]))
            for step in snap["steps"]:
                place = step["place"] or "-"
                plan = step["plan"]
                print(
                    f"  [{step['kind']}] {step['area']} / {step['name']} / {place} "
                    f"-> goal={plan['goal'] or '-'} reachable={plan['reachable']}"
                )
                print(f"     {step['route']}")
                for leg in plan["legs"]:
                    print(f"       • {leg['text']}")
                for line in step["lines"]:
                    print(f"     obj: {line}")
    return 0


if __name__ == "__main__":
    if "--dump" in sys.argv:
        raise SystemExit(dump())
    print("Run with --dump to inspect live quest routing, or launch server.py for the UI.")
