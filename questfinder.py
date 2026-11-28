"""Grim Dawn quest finder.

A separate always-on-top window. It reads the character's quests.gdd and the
quest text already installed with the game. It does not inject into Grim Dawn
or read the game's memory. The save updates when the game writes it.

Each quest also gets a route from the checkpoint in the last save. Grim Dawn
writes that checkpoint into map.dat when you change areas or the game saves.
The fog file keeps an old region name, so that name is not the current area.
"""

from __future__ import annotations

import ctypes
import json
import math
import re
import struct
import sys
import time
import tkinter as tk
from collections import deque
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
SETTINGS_PATH = APP_DIR / "settings.json"
GAME_DIR = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Grim Dawn")
STEAM_USERDATA = Path(r"C:\Program Files (x86)\Steam\userdata")
APP_ID = "219990"

BG = "#140e0a"
BG_RAISED = "#1e1610"
CARD = "#2a1e16"
CARD_EDGE = "#6e5233"
GOLD = "#e4c17a"
CREAM = "#f4ecdc"
MUTED = "#b4a38d"
TALK = "#e7c98a"
FIGHT = "#d98974"
GO = "#d7b56a"
DO = "#c7b6a0"
DIM = "#8c7d6b"

TAG_RE = re.compile(r"\{[^}]*\}")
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


def lz4_block_decompress(src: bytes, uncompressed_size: int) -> bytes:
    """Decompress one raw LZ4 block. Grim Dawn ARC parts use this, not a frame."""
    dst = bytearray()
    i = 0
    n = len(src)
    while len(dst) < uncompressed_size:
        if i >= n:
            break
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while True:
                extra = src[i]
                i += 1
                lit_len += extra
                if extra != 255:
                    break
        dst += src[i:i + lit_len]
        i += lit_len
        if len(dst) >= uncompressed_size:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        match_len = (token & 0x0F) + 4
        if (token & 0x0F) == 15:
            while True:
                extra = src[i]
                i += 1
                match_len += extra
                if extra != 255:
                    break
        start = len(dst) - offset
        if start < 0 or offset == 0:
            raise ValueError("bad lz4 offset")
        for _ in range(match_len):
            dst.append(dst[start])
            start += 1
            if len(dst) >= uncompressed_size:
                break
    if len(dst) < uncompressed_size:
        raise ValueError(f"lz4 short {len(dst)} != {uncompressed_size}")
    return bytes(dst[:uncompressed_size])


def load_arc(path: Path) -> dict[str, bytes]:
    data = path.read_bytes()
    magic, version, entries, _records, rec_size, str_size, rec_off = struct.unpack_from("<7I", data, 0)
    if magic != 0x435241 or version != 3:
        raise ValueError(f"{path} is not an ARC v3 archive")
    headers_off = rec_off + rec_size + str_size
    files: dict[str, bytes] = {}
    for index in range(entries):
        off = headers_off + index * 44
        (entry_type, offset, csize, dsize, _hash, _time, parts, first_part, slen, soff) = struct.unpack_from(
            "<5i q 4i", data, off
        )
        name = data[rec_off + rec_size + soff: rec_off + rec_size + soff + slen].decode("ascii", "replace")
        chunks: list[bytes] = []
        if entry_type == 1 and csize == dsize and parts <= 1:
            chunks.append(data[offset:offset + csize])
        else:
            for part in range(max(parts, 0)):
                poff, pcsize, pdsize = struct.unpack_from("<3i", data, rec_off + (first_part + part) * 12)
                raw = data[poff:poff + pcsize]
                if pcsize == pdsize:
                    chunks.append(raw)
                else:
                    chunks.append(lz4_block_decompress(raw, pdsize))
        files[name.replace("\\", "/")] = b"".join(chunks)
    return files


class GddReader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.key = 0
        self.table = [0] * 256

    def _raw(self, size: int) -> bytes:
        if self.pos + size > len(self.data):
            raise EOFError("quests.gdd ended early")
        blob = self.data[self.pos:self.pos + size]
        self.pos += size
        return blob

    def read_key(self) -> None:
        key = struct.unpack("<I", self._raw(4))[0] ^ 0x55555555
        self.key = key & 0xFFFFFFFF
        for index in range(256):
            key = ((key >> 1) | ((key << 31) & 0xFFFFFFFF)) & 0xFFFFFFFF
            key = (key * 39916801) & 0xFFFFFFFF
            self.table[index] = key

    def _update(self, raw: bytes) -> None:
        key = self.key
        for byte in raw:
            key ^= self.table[byte]
        self.key = key & 0xFFFFFFFF

    def read_int(self) -> int:
        raw = self._raw(4)
        value = (struct.unpack("<I", raw)[0] ^ self.key) & 0xFFFFFFFF
        self._update(raw)
        return value

    def next_int(self) -> int:
        raw = self._raw(4)
        return (struct.unpack("<I", raw)[0] ^ self.key) & 0xFFFFFFFF

    def read_byte(self) -> int:
        raw = self._raw(1)
        value = (raw[0] ^ self.key) & 0xFF
        self._update(raw)
        return value

    def read_utf16(self) -> str:
        count = self.read_int()
        if count > 80:
            raise ValueError("player name was not recognized")
        chars = []
        for _ in range(count):
            lo = self.read_byte()
            hi = self.read_byte()
            chars.append(chr(lo | (hi << 8)))
        return "".join(chars)

    def read_str(self) -> str:
        count = self.read_int()
        if count > 400:
            raise ValueError("player text was not recognized")
        return bytes(self.read_byte() for _ in range(count)).decode("latin1", "replace")

    def read_uid(self) -> str:
        return bytes(self.read_byte() for _ in range(16)).hex()

    def read_block_start(self) -> tuple[int, int]:
        block_type = self.read_int()
        length = self.next_int()
        return block_type, self.pos + length

    def read_block_end(self, end: int) -> None:
        if self.pos != end:
            raise ValueError(f"quest block ended at {self.pos}, expected {end}")
        if self.next_int() != 0:
            raise ValueError("quest block checksum was not 0")


def parse_gdd(path: Path) -> list[dict]:
    reader = GddReader(path.read_bytes())
    reader.read_key()
    if reader.read_int() != 0x58545351 or reader.read_int() != 0:
        raise ValueError("quests.gdd header was not recognized")
    for _ in range(16):
        reader.read_byte()
    block_type, end = reader.read_block_start()
    if block_type != 10 or reader.read_int() != 2:
        raise ValueError("quest token block was not recognized")
    for _ in range(reader.read_int()):
        length = reader.read_int()
        for _ in range(length):
            reader.read_byte()
    reader.read_block_end(end)
    block_type, end = reader.read_block_start()
    if block_type != 11 or reader.read_int() != 4:
        raise ValueError("quest list version was not recognized")
    quests = []
    for _ in range(reader.read_int()):
        quest_id = reader.read_int()
        for _ in range(16):
            reader.read_byte()
        inner, task_end = reader.read_block_start()
        if inner != 0:
            raise ValueError("quest task list was not recognized")
        tasks = []
        for _ in range(reader.read_int()):
            task_id = reader.read_int()
            for _ in range(16):
                reader.read_byte()
            body_type, body_end = reader.read_block_start()
            if body_type != 0:
                raise ValueError("quest task was not recognized")
            state = reader.read_int()
            reader.read_byte()
            reader.read_byte()
            while reader.pos + 4 <= body_end:
                reader.read_int()
            reader.pos = body_end
            reader.read_block_end(body_end)
            tasks.append({"id": task_id, "state": state})
        reader.read_block_end(task_end)
        quests.append({"id": quest_id, "tasks": tasks})
    reader.read_block_end(end)
    return quests


def qst_strings(blob: bytes) -> list[str]:
    if blob[:4] != b"QST2" or len(blob) < 16:
        raise ValueError("not a QST2 quest file")
    pos = struct.unpack_from("<I", blob, 8)[0]
    locales = struct.unpack_from("<I", blob, pos)[0]
    pos += 4
    if locales != 1:
        raise ValueError("quest file has no single locale block")
    length = struct.unpack_from("<I", blob, pos)[0]
    pos += 4
    if blob[pos:pos + length] != b"enUS":
        raise ValueError("quest file has no enUS text")
    pos += length
    count = struct.unpack_from("<I", blob, pos)[0]
    pos += 4
    strings = []
    for _ in range(count):
        length = struct.unpack_from("<I", blob, pos)[0]
        pos += 4
        strings.append(blob[pos:pos + length].decode("utf-8", "replace"))
        pos += length
    return strings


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
    """Split journal strings into tasks.

    A task is a short title followed by a lore paragraph. Instruction lines
    after that, including ones separated by empty padding, stay on that task.
    """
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


def clean_text(text: str) -> str:
    text = text.replace("{^n}", "\n").replace("{^N}", "\n")
    text = TAG_RE.sub("", text)
    text = text.replace("\r", "")
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def quest_archives() -> list[Path]:
    found = []
    if not GAME_DIR.is_dir():
        return found
    preferred = [
        GAME_DIR / "resources" / "Quests.arc",
        GAME_DIR / "gdx1" / "resources" / "Quests.arc",
        GAME_DIR / "gdx2" / "resources" / "Quests.arc",
        GAME_DIR / "gdx3" / "resources" / "Quests.arc",
    ]
    seen = set()
    for path in preferred:
        if path.is_file():
            found.append(path)
            seen.add(path.resolve())
    for path in GAME_DIR.rglob("Quests.arc"):
        resolved = path.resolve()
        if resolved not in seen and "mods" not in {part.lower() for part in path.parts}:
            found.append(path)
            seen.add(resolved)
    return found


def load_catalog() -> dict[int, dict]:
    catalog = {}
    for archive in quest_archives():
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


def find_save_roots() -> list[Path]:
    roots = []
    if STEAM_USERDATA.is_dir():
        for user_dir in STEAM_USERDATA.iterdir():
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
    found = []
    seen = set()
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
    names = []
    for name in ("Normal", "Elite", "Ultimate"):
        if (world / name / "quests.gdd").is_file():
            names.append(name)
    return names


def quest_file(character_dir: Path, difficulty: str) -> Path:
    return character_dir / "levels_world001.map" / difficulty / "quests.gdd"


def display_name(folder_name: str) -> str:
    if folder_name.startswith("_"):
        return folder_name[1:]
    return folder_name


def is_main(file_name: str) -> bool:
    leaf = file_name.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return leaf.startswith("mq_")


def kind_of(text: str) -> str:
    lowered = text.lower()
    if any(lowered.startswith(verb) for verb in ("speak", "talk", "tell", "report", "return", "inform", "meet", "ask")):
        return "TALK"
    if any(lowered.startswith(verb) for verb in ("slay", "kill", "destroy", "defeat", "clear", "fight")):
        return "FIGHT"
    if any(lowered.startswith(verb) for verb in ("find", "go", "travel", "enter", "recover", "collect", "search", "locate", "reach", "head", "secure", "claim", "access")):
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
            steps.append({
                "id": quest["id"],
                "area": "Unlisted quest",
                "name": f"Quest {quest['id']:#010x}",
                "place": "",
                "lines": ["This quest is active, but its text is not in the installed quest files."],
                "detail": "",
                "kind": "DO",
                "main": False,
                "aligned": True,
            })
            continue
        grouped = info["tasks"]
        aligned = len(grouped) == len(tasks)
        if aligned:
            current = [grouped[index] for index, task in enumerate(tasks) if task["state"] == 2]
            if not current:
                current = [grouped[index] for index, task in enumerate(tasks) if task["state"] != 3]
        else:
            current = grouped
        lines = []
        detail = ""
        for task in current:
            lines.extend(_instruction_lines(task))
            if not detail and task["description"]:
                detail = clean_text(task["description"])
        if not lines:
            lines = [info["name"]]
        # Drop duplicate lines while keeping order.
        unique = []
        seen = set()
        for line in lines:
            key = line.lower()
            if key not in seen:
                seen.add(key)
                unique.append(line)
        steps.append({
            "id": quest["id"],
            "area": info["area"] or "Unknown",
            "name": info["name"],
            "place": find_place(unique, detail, info["area"]),
            "lines": unique,
            "detail": detail,
            "kind": kind_of(unique[0]),
            "main": is_main(info["file"]),
            "aligned": aligned,
        })
    main_areas = {step["area"] for step in steps if step["main"]}
    steps.sort(key=lambda step: (
        step["area"] not in main_areas,
        step["area"].lower(),
        not step["main"],
        step["name"].lower(),
    ))
    return steps


def age_text(path: Path) -> str:
    age = max(0, time.time() - path.stat().st_mtime)
    if age < 90:
        return "saved just now"
    if age < 3600:
        minutes = int(age // 60)
        unit = "min" if minutes == 1 else "min"
        return f"saved {minutes} {unit} ago"
    if age < 86400:
        hours = int(age // 3600)
        unit = "hour" if hours == 1 else "hours"
        return f"saved {hours} {unit} ago"
    days = int(age // 86400)
    unit = "day" if days == 1 else "days"
    return f"saved {days} {unit} ago"


def load_settings() -> dict:
    if SETTINGS_PATH.is_file():
        try:
            return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def save_settings(settings: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2), encoding="utf-8")


# Main-road links between riftgate hubs. Side paths are dead ends so a walk
# is not shortened by a road the character has not actually opened.
ROAD = (
    ("Devil's Crossing", "Lower Crossing"),
    ("Lower Crossing", "Wightmire"),
    ("Wightmire", "Foggy Bank"),
    ("Wightmire", "Burrwitch Outskirts"),
    ("Foggy Bank", "Flooded Passage"),
    ("Flooded Passage", "Burrwitch Outskirts"),
    ("Burrwitch Outskirts", "Burrwitch Village"),
    ("Burrwitch Village", "Warden's Cellar"),
    ("Warden's Cellar", "Underground Transit"),
    ("Underground Transit", "Warden's Laboratory"),
    ("Devil's Crossing", "Arkovian Foothills"),
    ("Arkovian Foothills", "Old Arkovia"),
    ("Arkovian Foothills", "Cronley's Hideout"),
    ("Old Arkovia", "Twin Falls"),
    ("Twin Falls", "Broken Hills"),
    ("Broken Hills", "Smuggler's Pass"),
    ("Smuggler's Pass", "Deadman's Gulch"),
    ("Deadman's Gulch", "Pine Barrens"),
    ("Pine Barrens", "Homestead"),
    ("Deadman's Gulch", "Prospector's Trail"),
    ("Homestead", "Rotting Croplands"),
    ("Homestead", "Blood Grove"),
    ("Blood Grove", "Sorrow's Bastion"),
    ("Homestead", "Darkvale Gate"),
    ("Darkvale Gate", "Asterkarn Road"),
    ("Asterkarn Road", "Asterkarn Mountains"),
    ("Asterkarn Mountains", "Asterkarn Valley"),
    ("Asterkarn Valley", "Fort Ikon"),
    ("Fort Ikon", "Plains of Strife"),
    ("Plains of Strife", "Gates of Necropolis"),
    ("Gates of Necropolis", "Necropolis Interior"),
)

CANON = {
    "tagRiftDevilsCrossing": "Devil's Crossing",
    "tagRiftLowerCrossing": "Lower Crossing",
    "tagRiftWightmire": "Wightmire",
    "tagRiftBurrwitchRoad": "Foggy Bank",
    "tagRiftBurrwitchOutskirts": "Burrwitch Outskirts",
    "tagRiftFloodedPassage": "Flooded Passage",
    "tagRiftBurrwitchVillage": "Burrwitch Village",
    "tagRiftWardensCellar": "Warden's Cellar",
    "tagRiftWardensLabratory01": "Underground Transit",
    "tagRiftWardensLabratory02": "Warden's Laboratory",
    "tagRiftArkovianFoothills": "Arkovian Foothills",
    "tagRiftOldArkovia": "Old Arkovia",
    "tagRiftCronleysHideout": "Cronley's Hideout",
    "tagRiftTwinFalls": "Twin Falls",
    "tagRiftBrokenHills": "Broken Hills",
    "tagRiftSmugglersPass": "Smuggler's Pass",
    "tagRiftDeadmansGulch": "Deadman's Gulch",
    "tagRiftSmugglersRoad": "Prospector's Trail",
    "tagRiftJaggedWaste": "Pine Barrens",
    "tagRiftHomestead": "Homestead",
    "tagRiftRottedCroplands": "Rotting Croplands",
    "tagRiftBloodGrove": "Blood Grove",
    "tagRiftSorrowsBastion": "Sorrow's Bastion",
    "tagRiftDarkvale": "Darkvale Gate",
    "tagRiftAlpineRoad": "Asterkarn Road",
    "tagRiftAlpineGate": "Asterkarn Mountains",
    "tagRiftAlpineValley": "Asterkarn Valley",
    "tagRiftAlpineFort": "Fort Ikon",
    "tagRiftPlainsofStrife": "Plains of Strife",
    "tagRiftPlaintsofStrife": "Plains of Strife",
    "tagRiftNecropolisGate": "Gates of Necropolis",
    "tagRiftNecropolisInterior": "Necropolis Interior",
}

# Places with no riftgate of their own. The note is the last on-foot step.
SPECIAL = {
    "steps of torment": (
        "Broken Hills",
        "Kalderos waits outside the Steps of Torment.",
    ),
    "conflagration": (
        "Homestead",
        "From the Homestead riftgate, head north-east through the aetherfire road into the Conflagration. The cannons are at the far end, by the broken bridge.",
    ),
}

DIFF_INDEX = {"Normal": 0, "Elite": 1, "Ultimate": 2}


def build_graph() -> dict[str, list[str]]:
    graph: dict[str, list[str]] = {}
    for left, right in ROAD:
        graph.setdefault(left, []).append(right)
        graph.setdefault(right, []).append(left)
    return graph


GRAPH = build_graph()
HUB_BY_NORM = {name.lower(): name for name in GRAPH}

# Rough Cairn layout, north at the top. Numbers are percent across the map.
# These are the roads between riftgates, not a live copy of the game's map.
MAP_POS = {
    "Devil's Crossing": (10, 58),
    "Lower Crossing": (16, 70),
    "Wightmire": (22, 52),
    "Foggy Bank": (30, 42),
    "Flooded Passage": (36, 50),
    "Burrwitch Outskirts": (28, 62),
    "Burrwitch Village": (36, 70),
    "Warden's Cellar": (42, 78),
    "Underground Transit": (48, 84),
    "Warden's Laboratory": (54, 88),
    "Arkovian Foothills": (34, 44),
    "Cronley's Hideout": (42, 30),
    "Old Arkovia": (46, 40),
    "Twin Falls": (54, 44),
    "Broken Hills": (62, 48),
    "Smuggler's Pass": (66, 58),
    "Deadman's Gulch": (72, 50),
    "Prospector's Trail": (76, 60),
    "Pine Barrens": (78, 44),
    "Homestead": (84, 40),
    "Rotting Croplands": (74, 32),
    "Blood Grove": (80, 26),
    "Sorrow's Bastion": (64, 18),
    "Darkvale Gate": (90, 50),
    "Asterkarn Road": (94, 40),
    "Asterkarn Mountains": (96, 30),
    "Asterkarn Valley": (90, 20),
    "Fort Ikon": (96, 8),
    "Plains of Strife": (88, 12),
    "Gates of Necropolis": (98, 16),
    "Necropolis Interior": (98, 26),
}

# Quest spots that are not riftgates. The arrow finishes on these.
PLACE_POS = {
    "conflagration": (90, 34),
    "steps of torment": (60, 60),
}
SPUR = {
    "conflagration": "Homestead",
    "steps of torment": "Broken Hills",
}


def normalize_place(name: str) -> str:
    name = name.replace("\u2019", "'").replace("\u2018", "'")
    name = " ".join(name.split()).lower()
    if name.startswith("the "):
        name = name[4:]
    if name.endswith(" rift"):
        name = name[:-5].strip()
    return name


def load_world() -> dict:
    path = APP_DIR / "world.json"
    empty = {"regions": {}, "gates": {}}
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    return {
        "regions": {str(key).lower(): value for key, value in data.get("regions", {}).items()},
        "gates": {str(key).lower(): value for key, value in data.get("gates", {}).items()},
    }


def load_rift_names() -> dict[str, str]:
    names: dict[str, str] = {}
    if not GAME_DIR.is_dir():
        return names
    relatives = (
        "resources/Text_EN.arc",
        "gdx1/resources/Text_EN.arc",
        "gdx2/resources/Text_EN.arc",
        "gdx3/resources/Text_EN.arc",
    )
    for relative in relatives:
        path = GAME_DIR / relative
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


def resolve_hub(tag: str, names: dict[str, str]) -> str:
    if not tag.startswith("tag"):
        return ""
    written = names.get(tag, "")
    if written:
        found = HUB_BY_NORM.get(normalize_place(written))
        if found:
            return found
    return CANON.get(tag, "")


def _skip_block(reader: GddReader) -> int:
    kind, end = reader.read_block_start()
    while reader.pos < end:
        reader.read_byte()
    reader.read_block_end(end)
    return kind


def _read_uids(reader: GddReader) -> list[str]:
    count = reader.read_int()
    if count > 200:
        raise ValueError("riftgate list was not recognized")
    return [reader.read_uid() for _ in range(count)]


def unlocked_gate_uids(path: Path) -> list[list[str]]:
    """Return unlocked riftgate ids for Normal, Elite, and Ultimate.

    Inventory items are skipped. Their layout changed in this game version
    and the route only needs the teleporter list that follows them.
    """
    reader = GddReader(path.read_bytes())
    reader.read_key()
    if reader.read_int() != 0x58434447:
        raise ValueError("player.gdc header was not recognized")
    reader.read_int()
    reader.read_utf16()
    reader.read_byte()
    reader.read_str()
    reader.read_int()
    reader.read_byte()
    reader.read_byte()
    if reader.next_int() != 0:
        raise ValueError("player.gdc header checksum was not 0")
    reader.read_int()
    reader.read_uid()
    if _skip_block(reader) != 1 or _skip_block(reader) != 2:
        raise ValueError("player.gdc blocks were not recognized")
    kind, end = reader.read_block_start()
    if kind != 3:
        raise ValueError("inventory block was not recognized")
    reader.read_int()
    if reader.read_byte():
        bags = reader.read_int()
        reader.read_int()
        reader.read_int()
        if bags > 12:
            raise ValueError("inventory was not recognized")
        for _ in range(bags):
            if _skip_block(reader) != 0:
                raise ValueError("inventory sack was not recognized")
    while reader.pos < end:
        reader.read_byte()
    reader.read_block_end(end)
    kind, end = reader.read_block_start()
    if kind != 4:
        raise ValueError("stash block was not recognized")
    reader.read_int()
    tabs = reader.read_int()
    if tabs > 20:
        raise ValueError("stash was not recognized")
    for _ in range(tabs):
        if _skip_block(reader) != 0:
            raise ValueError("stash tab was not recognized")
    while reader.pos < end:
        reader.read_byte()
    reader.read_block_end(end)
    kind, end = reader.read_block_start()
    if kind != 5:
        raise ValueError("spawn block was not recognized")
    reader.read_int()
    for _ in range(3):
        _read_uids(reader)
    for _ in range(3):
        reader.read_uid()
    reader.read_block_end(end)
    kind, end = reader.read_block_start()
    if kind != 6:
        raise ValueError("riftgate block was not recognized")
    reader.read_int()
    groups = [_read_uids(reader) for _ in range(3)]
    reader.read_block_end(end)
    return groups


def load_spawns() -> dict[str, str]:
    path = APP_DIR / "spawns.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key).lower(): str(value) for key, value in data.items()}


def spawn_uid(data: bytes) -> str:
    """Checkpoint id at the end of map.dat. Empty when the save has no checkpoint."""
    pos = 0

    def take(size: int) -> bytes:
        nonlocal pos
        if size < 0 or pos + size > len(data):
            raise ValueError("map.dat was not recognized")
        blob = data[pos:pos + size]
        pos += size
        return blob

    def u32() -> int:
        return struct.unpack("<I", take(4))[0]

    def key() -> str:
        size = u32()
        if size > 64:
            raise ValueError("map.dat was not recognized")
        return take(size).decode("ascii")

    def text() -> None:
        size = u32()
        if size > 200:
            raise ValueError("map.dat was not recognized")
        take(size)

    if key() != "mapVersion" or u32() != 2:
        raise ValueError("map.dat was not recognized")
    if key() != "mapPath":
        raise ValueError("map.dat was not recognized")
    text()
    if key() != "modName":
        raise ValueError("map.dat was not recognized")
    text()
    if key() != "streamSpawnCoords":
        raise ValueError("map.dat was not recognized")
    if u32() != 1:
        return ""
    if key() != "spawnCoords":
        raise ValueError("map.dat was not recognized")
    rest = data[pos:]
    basis = struct.pack("<9f", 1, 0, 0, 0, 1, 0, 0, 0, 1)
    if len(rest) != 64 or not rest.startswith(basis):
        raise ValueError("map.dat checkpoint was not recognized")
    return rest[48:64].hex()


def fow_region(data: bytes) -> str:
    """First region name stored in the fog file. It is not the current area."""
    marker = data.find(b"FOWX")
    start = marker + 4 if marker >= 0 else 0
    limit = min(len(data) - 8, start + 512)
    for index in range(start, max(start, limit)):
        length = struct.unpack_from("<I", data, index)[0]
        if not 12 <= length <= 64 or index + 4 + length > len(data):
            continue
        blob = data[index + 4:index + 4 + length]
        lowered = blob.lower()
        if not lowered.startswith(b"levels/region") or not lowered.endswith(b".lvl"):
            continue
        try:
            text = blob.decode("ascii")
        except UnicodeDecodeError:
            continue
        return text.replace("\\", "/").lower()
    return ""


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


def newest_fow(rows: list[tuple[str, Path]]) -> tuple[str, Path] | None:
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


def read_where(character_dir: Path, difficulty: str, world: dict, names: dict[str, str], spawns: dict[str, str]) -> dict:
    unlocked: set[str] = set()
    player = character_dir / "player.gdc"
    try:
        groups = unlocked_gate_uids(player)
        index = DIFF_INDEX.get(difficulty, 0)
        gates = world.get("gates", {})
        for uid in groups[index]:
            hub = resolve_hub(gates.get(uid.lower(), ""), names)
            if hub:
                unlocked.add(hub)
    except (OSError, ValueError, EOFError, IndexError):
        pass
    area = None
    known = False
    crucible = False
    try:
        rows = []
        for world_name, fow in world_fows(character_dir, difficulty):
            dat = fow.with_name("map.dat")
            if dat.is_file():
                rows.append((world_name, dat))
        newest = newest_fow(rows)
        if newest is not None:
            world_name, path = newest
            if world_name.lower() != "levels_world001.map":
                crucible = True
            else:
                hub = resolve_hub(spawns.get(spawn_uid(path.read_bytes()).lower(), ""), names)
                if hub:
                    area = hub
                    known = True
    except (OSError, ValueError):
        pass
    return {"area": area, "known": known, "crucible": crucible, "unlocked": unlocked}


def match_label(text: str) -> tuple[str, str] | None:
    key = normalize_place(text)
    if not key:
        return None
    padded = f" {key} "
    for special, (hub, note) in SPECIAL.items():
        if f" {special} " in padded:
            return hub, note
    found = []
    for norm, hub in HUB_BY_NORM.items():
        if f" {norm} " in padded:
            found.append(hub)
    if not found:
        return None
    found.sort(key=len, reverse=True)
    return found[0], ""


def destination_for(step: dict) -> tuple[str, str, str]:
    place = step.get("place") or ""
    fields = [place]
    fields.extend(step.get("lines") or [])
    fields.append(step.get("name") or "")
    fields.append(step.get("detail") or "")
    fields.append(step.get("area") or "")
    goal = ""
    note = ""
    for field in fields:
        found = match_label(field)
        if not found:
            continue
        goal, note = found
        break
    if goal == "Fort Ikon" and not note:
        objectives = " ".join(step.get("lines") or []).lower()
        if "lucius" in objectives:
            note = "Commander Lucius is in the fort armory."
    label = place or goal or step.get("area") or "this quest"
    return goal, note, label


def bfs(start: str, goal: str) -> list[str] | None:
    if start not in GRAPH or goal not in GRAPH:
        return None
    if start == goal:
        return [start]
    previous = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        for nxt in GRAPH[node]:
            if nxt in previous:
                continue
            previous[nxt] = node
            if nxt == goal:
                path = [goal]
                while path[-1] != start:
                    path.append(previous[path[-1]])
                path.reverse()
                return path
            queue.append(nxt)
    return None


def choose_path(current: str | None, unlocked: set[str], goal: str) -> tuple[list[str], bool] | None:
    if goal not in GRAPH:
        return None
    starts = []
    if current and current in GRAPH:
        starts.append(current)
    for hub in sorted(unlocked):
        if hub in GRAPH and hub not in starts:
            starts.append(hub)
    best = None
    for start in starts:
        path = bfs(start, goal)
        if not path:
            continue
        walks = len(path) - 1
        rift = not (current and start == current)
        rank = (walks, 1 if rift else 0, start.lower())
        if best is None or rank < best[0]:
            best = (rank, path, rift)
    if best is None:
        return None
    return best[1], best[2]


def _english_list(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def phrase_path(path: list[str], rift: bool, goal: str) -> str:
    if not rift and len(path) == 1:
        return "You are in this area."
    if not rift and len(path) == 2:
        return f"Walk to {goal}."
    if not rift:
        return f"Walk through {_english_list(path[1:-1])} to {goal}."
    if len(path) == 1:
        return f"Open a riftgate to {goal}."
    if len(path) == 2:
        return f"Open a riftgate to {path[0]}, then walk to {goal}."
    return f"Open a riftgate to {path[0]}, then walk through {_english_list(path[1:-1])} to {goal}."


def route_plan(step: dict, where: dict) -> dict:
    goal, note, label = destination_for(step)
    current = where["area"] if where["known"] and not where["crucible"] else None
    chosen = choose_path(current, where["unlocked"], goal) if goal else None
    path, rift = chosen if chosen else ([], False)
    return {
        "goal": goal,
        "note": note,
        "label": label,
        "current": current,
        "path": path,
        "rift": bool(rift) if chosen else False,
        "known": where["known"],
        "crucible": where["crucible"],
        "reachable": chosen is not None,
    }


def route_text(step: dict, where: dict) -> str:
    plan = step.get("plan") or route_plan(step, where)
    if not plan["reachable"]:
        text = f"Head to {plan['label']}."
    else:
        text = phrase_path(plan["path"], plan["rift"], plan["goal"])
    if plan["crucible"]:
        text = "You are in the Crucible. " + text
    elif not plan["known"]:
        text = "The last save did not name the area. " + text
    if plan["note"]:
        if not text.endswith("."):
            text += "."
        text += " " + plan["note"]
    return text


class QuestFinder(tk.Tk):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.catalog = load_catalog()
        self.world = load_world()
        self.spawns = load_spawns()
        self.rift_names = load_rift_names()
        self.roots = find_save_roots()
        self.character_rows = characters(self.roots)
        self.expanded: set[int] = set()
        self.selected_id = None
        self.seen_stamp = None
        self._steps: list[dict] = []
        self._where: dict = {"area": None, "known": False, "crucible": False, "unlocked": set()}
        self.title("Quest Finder")
        self.configure(bg=BG)
        self.minsize(900, 520)
        self._apply_geometry()
        self.attributes("-topmost", bool(self.settings.get("always_on_top", True)))
        try:
            self.attributes("-alpha", float(self.settings.get("opacity", 1.0)))
        except tk.TclError:
            pass
        self._build()
        self._select_initial()
        self.reload()
        self.after(2000, self.poll)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<F5>", lambda _event: self.reload())

    def _default_geometry(self) -> str:
        width = 980
        screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        screen_h = ctypes.windll.user32.GetSystemMetrics(1)
        height = min(720, max(480, screen_h - 80))
        x = max(0, screen_w - width - 20)
        return f"{width}x{height}+{x}+32"

    def _apply_geometry(self) -> None:
        saved = self.settings.get("geometry")
        if not saved:
            self.geometry(self._default_geometry())
            return
        match = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", str(saved))
        if not match:
            self.geometry(saved)
            return
        width, height, x, y = (int(part) for part in match.groups())
        if width < 640:
            x = x + width - 980
            width = 980
        width, height, x, y = self._fit_screen(width, height, x, y)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _fit_screen(self, width: int, height: int, x: int, y: int) -> tuple[int, int, int, int]:
        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

        user32 = ctypes.windll.user32
        user32.MonitorFromRect.restype = ctypes.c_void_p
        rect = RECT(x, y, x + width, y + height)
        monitor = user32.MonitorFromRect(ctypes.byref(rect), 2)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return width, height, x, y
        work = info.rcWork
        span_x = max(1, work.right - work.left)
        span_y = max(1, work.bottom - work.top)
        width = min(width, max(900, span_x - 16))
        height = min(height, max(520, span_y - 16))
        if y < work.top:
            y = work.top + 8
        if y + height > work.bottom:
            y = max(work.top + 8, work.bottom - height - 8)
        if x < work.left:
            x = work.left + 8
        if x + width > work.right:
            x = max(work.left + 8, work.right - width - 8)
        return width, height, x, y

    def _build(self) -> None:
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=16, pady=(10, 4))
        tk.Label(header, text="WHERE TO GO", bg=BG, fg=GOLD, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        self.status = tk.Label(
            header, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9),
            anchor="w", justify="left", wraplength=900,
        )
        self.status.pack(anchor="w", pady=(2, 0))

        self.picks = tk.Frame(self, bg=BG)
        self.picks.pack(fill="x", padx=16, pady=(0, 8))
        picks = self.picks
        self.character_var = tk.StringVar()
        self.difficulty_var = tk.StringVar()
        self.character_menu = tk.OptionMenu(picks, self.character_var, "")
        self.difficulty_menu = tk.OptionMenu(picks, self.difficulty_var, "")
        for menu in (self.character_menu, self.difficulty_menu):
            menu.configure(bg=CARD, fg=CREAM, activebackground=CARD_EDGE, activeforeground=CREAM,
                           highlightthickness=0, relief="flat", font=("Segoe UI", 9))
            menu["menu"].configure(bg=CARD, fg=CREAM, activebackground=CARD_EDGE, activeforeground=CREAM,
                                   font=("Segoe UI", 9))
        self.character_menu.pack(side="left")
        self.difficulty_menu.pack(side="left", padx=(8, 0))

        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True, padx=(10, 8))
        self.body.grid_columnconfigure(0, weight=1)
        self.body.grid_columnconfigure(1, weight=0, minsize=380)
        self.body.grid_rowconfigure(0, weight=1)
        self.map_canvas = tk.Canvas(self.body, bg="#100c09", highlightthickness=0, bd=0)
        self.map_canvas.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 4))
        self.map_canvas.bind("<Configure>", lambda _event: self._draw_map())
        self.map_canvas.bind("<Button-1>", self._on_map_click)
        self.mid = tk.Frame(self.body, bg=BG)
        self.mid.grid(row=0, column=1, sticky="nsew")
        mid = self.mid
        self.canvas = tk.Canvas(mid, bg=BG, highlightthickness=0, bd=0)
        self.scroll = tk.Scrollbar(mid, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self.window_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

        footer = tk.Frame(self, bg=BG)
        footer.pack(fill="x", padx=16, pady=(6, 12))
        self.note = tk.Label(
            footer,
            text="Click a quest to aim the arrow. Click it again for the journal. The map uses your last saved checkpoint. Grim Dawn writes that when you change areas or the game saves.",
            bg=BG, fg=DIM, font=("Segoe UI", 8), wraplength=920, justify="left", anchor="w",
        )
        self.note.pack(anchor="w")
        row = tk.Frame(footer, bg=BG)
        row.pack(fill="x", pady=(6, 0))
        self.top_var = tk.BooleanVar(value=bool(self.settings.get("always_on_top", True)))
        top = tk.Checkbutton(
            row, text="Always on top", variable=self.top_var, command=self._toggle_top,
            bg=BG, fg=CREAM, selectcolor=CARD, activebackground=BG, activeforeground=GOLD,
            highlightthickness=0, font=("Segoe UI", 9),
        )
        top.pack(side="left")
        tk.Button(
            row, text="Refresh", command=self.reload, bg=CARD, fg=GOLD, activebackground=CARD_EDGE,
            activeforeground=CREAM, relief="flat", font=("Segoe UI", 9), padx=10, pady=2,
        ).pack(side="right")

    def _style_menu(self, menu: tk.OptionMenu, values: list[str], variable: tk.StringVar, command) -> None:
        menu["menu"].delete(0, "end")
        for value in values:
            menu["menu"].add_command(label=value, command=lambda chosen=value: self._choose(variable, chosen, command))
        if values and variable.get() not in values:
            variable.set(values[0])

    def _choose(self, variable: tk.StringVar, value: str, command) -> None:
        variable.set(value)
        command()

    def _select_initial(self) -> None:
        names = [display_name(name) for name, _folder in self.character_rows]
        folders = [name for name, _folder in self.character_rows]
        self._style_menu(self.character_menu, names or ["No character"], self.character_var, self._character_changed)
        wanted = self.settings.get("character", "_Xavier")
        if wanted in folders:
            self.character_var.set(display_name(wanted))
        elif names:
            self.character_var.set(names[0])
        if len(self.character_rows) > 1:
            self.character_menu.pack(side="left")
        else:
            self.character_menu.pack_forget()
        self._fill_difficulties()

    def _current_character(self) -> Path | None:
        label = self.character_var.get()
        for name, folder in self.character_rows:
            if display_name(name) == label:
                return folder
        return None

    def _fill_difficulties(self) -> None:
        folder = self._current_character()
        names = difficulties(folder) if folder else []
        self._style_menu(self.difficulty_menu, names or ["Normal"], self.difficulty_var, self.reload)
        if len(names) > 1:
            self.difficulty_menu.pack(side="left", padx=(8, 0))
        else:
            self.difficulty_menu.pack_forget()
        if len(self.character_rows) > 1 or len(names) > 1:
            self.picks.pack(fill="x", padx=16, pady=(0, 8), before=self.body)
        else:
            self.picks.pack_forget()
        wanted = self.settings.get("difficulty", "Normal")
        if wanted in names:
            self.difficulty_var.set(wanted)
        elif names:
            best = names[0]
            for name in names:
                path = quest_file(folder, name)
                try:
                    quests = parse_gdd(path)
                except (OSError, ValueError, EOFError):
                    continue
                if any(not all(task["state"] == 3 for task in quest["tasks"]) and any(task["state"] in (2, 3) for task in quest["tasks"]) for quest in quests):
                    best = name
                    break
            self.difficulty_var.set(best)

    def _character_changed(self) -> None:
        self._fill_difficulties()
        self.reload()

    def _on_inner(self, _event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event) -> None:
        self.canvas.itemconfigure(self.window_id, width=event.width)

    def _on_wheel(self, event) -> None:
        pointer = self.winfo_containing(self.winfo_pointerx(), self.winfo_pointery())
        if pointer is self.map_canvas:
            return
        self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _toggle_top(self) -> None:
        self.attributes("-topmost", bool(self.top_var.get()))

    def poll(self) -> None:
        try:
            folder = self._current_character()
            if folder is not None:
                stamp = watch_stamp(folder, self.difficulty_var.get())
                if stamp != self.seen_stamp:
                    self.reload()
        except OSError:
            pass
        self.after(2000, self.poll)

    def reload(self) -> None:
        try:
            scroll = self.canvas.yview()[0]
        except tk.TclError:
            scroll = 0
        for child in self.inner.winfo_children():
            child.destroy()
        folder = self._current_character()
        if folder is None:
            self._steps = []
            self.status.configure(text="No Grim Dawn character save was found.")
            self._message("No character save was found under the Steam Grim Dawn folder.")
            self._draw_map()
            return
        path = quest_file(folder, self.difficulty_var.get())
        if not path.is_file():
            self._steps = []
            self.status.configure(text=f"{display_name(folder.name)} · {self.difficulty_var.get()}")
            self._message("No quest file for this difficulty yet.")
            self._draw_map()
            return
        try:
            quests = parse_gdd(path)
            self.seen_stamp = watch_stamp(folder, self.difficulty_var.get())
        except (OSError, ValueError, EOFError) as error:
            self.status.configure(text="Could not read the quest save. It may be mid-write.")
            self._message(str(error))
            self._draw_map()
            return
        where = read_where(folder, self.difficulty_var.get(), self.world, self.rift_names, self.spawns)
        self._where = where
        steps = active_steps(self.catalog, quests)
        for step in steps:
            if not step["place"]:
                goal, _note, _label = destination_for(step)
                if goal:
                    step["place"] = goal
            step["plan"] = route_plan(step, where)
            step["route"] = route_text(step, where)
        who = display_name(folder.name)
        count = len(steps)
        noun = "place" if count == 1 else "places"
        if where["crucible"]:
            area_bit = "Crucible"
        elif where["area"]:
            area_bit = where["area"]
        else:
            area_bit = "area not in last save"
        self.status.configure(
            text=f"{who}  ·  {self.difficulty_var.get()}  ·  {area_bit}  ·  {age_text(path)}  ·  {count} {noun}"
        )
        self._steps = steps
        live_ids = {step["id"] for step in steps}
        if self.selected_id not in live_ids:
            mains = [step for step in steps if step["main"]]
            self.selected_id = (mains or steps)[0]["id"] if steps else None
        if not steps:
            self._message("No quests are in progress on this difficulty.\n\nFinished and not-yet-started quests stay out of the list.")
            self._draw_map()
            return
        current_area = None
        for step in steps:
            if step["area"] != current_area:
                current_area = step["area"]
                tk.Label(
                    self.inner, text=current_area.upper(), bg=BG, fg=GOLD,
                    font=("Segoe UI", 9, "bold"), anchor="w",
                ).pack(fill="x", padx=8, pady=(8, 2))
            self._card(step)
        self.canvas.yview_moveto(scroll)
        self._draw_map()

    def _px(self, xy: tuple[float, float], width: int, height: int) -> tuple[float, float]:
        left, top, right, bottom = 52, 36, 28, 58
        span_x = max(1, width - left - right)
        span_y = max(1, height - top - bottom)
        return left + xy[0] / 100 * span_x, top + xy[1] / 100 * span_y

    def _end_xy(self, step: dict) -> tuple[float, float] | None:
        place = normalize_place(step.get("place") or "")
        if place in PLACE_POS:
            return PLACE_POS[place]
        goal = (step.get("plan") or {}).get("goal")
        if goal in MAP_POS:
            return MAP_POS[goal]
        return None

    def _curve(self, start: tuple[float, float], end: tuple[float, float]) -> list[tuple[float, float]]:
        ax, ay = start
        bx, by = end
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy) or 1
        px, py = -dy / length, dx / length
        # Keep the arc south of the straight line so it does not cross other quests.
        if py < 0:
            px, py = -px, -py
        bend = length * 0.28
        cx, cy = (ax + bx) / 2 + px * bend, (ay + by) / 2 + py * bend
        points = []
        for index in range(17):
            t = index / 16
            u = 1 - t
            points.append((
                u * u * ax + 2 * u * t * cx + t * t * bx,
                u * u * ay + 2 * u * t * cy + t * t * by,
            ))
        return points

    def _arrow_points(self, step: dict) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """Return a rift curve and a walk line, in map percent."""
        plan = step.get("plan") or {}
        end = self._end_xy(step)
        path = [name for name in plan.get("path") or [] if name in MAP_POS]
        current = plan.get("current")
        rift: list[tuple[float, float]] = []
        walk: list[tuple[float, float]] = []
        if plan.get("rift") and current in MAP_POS and path:
            rift = self._curve(MAP_POS[current], MAP_POS[path[0]])
            walk = [MAP_POS[name] for name in path]
        elif path:
            walk = [MAP_POS[name] for name in path]
        if end and walk and walk[-1] != end:
            walk.append(end)
        elif end and not walk and current in MAP_POS and MAP_POS[current] != end:
            walk = [MAP_POS[current], end]
        if len(walk) < 2:
            walk = []
        return rift, walk

    def _flat(self, points: list[tuple[float, float]], width: int, height: int) -> list[float]:
        flat = []
        for point in points:
            x, y = self._px(point, width, height)
            flat.extend((x, y))
        return flat

    def _map_caption(self, step: dict | None) -> str:
        where = self._where
        if where.get("crucible"):
            saved = "Last save: Crucible"
        elif where.get("area"):
            saved = f"Last save: {where['area']}"
        else:
            saved = "Last save did not name an area"
        if step is None:
            return saved
        plan = step.get("plan") or {}
        place = step.get("place") or plan.get("goal") or step.get("name")
        path = plan.get("path") or []
        local = normalize_place(step.get("place") or "") in PLACE_POS
        if plan.get("current") and path and not plan.get("rift") and len(path) == 1 and not local:
            aim = f"{place}: you are in this area"
        elif plan.get("rift") and path:
            if len(path) == 1 and not local:
                aim = f"Riftgate to {path[0]}"
            else:
                aim = f"Riftgate to {path[0]}, then on to {place}"
        elif path or local:
            aim = f"On foot to {place}"
        else:
            aim = step.get("route") or place
        return f"{step['name']}  ·  {aim}\n{saved}"

    def _arrowhead(self, canvas: tk.Canvas, x1: float, y1: float, x2: float, y2: float) -> None:
        angle = math.atan2(y2 - y1, x2 - x1)
        length = 18
        spread = 0.42
        canvas.create_polygon(
            x2, y2,
            x2 - length * math.cos(angle - spread), y2 - length * math.sin(angle - spread),
            x2 - length * math.cos(angle + spread), y2 - length * math.sin(angle + spread),
            fill=GOLD, outline=CREAM,
        )

    def _draw_map(self) -> None:
        canvas = self.map_canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width < 40 or height < 40:
            return
        canvas.create_rectangle(0, 0, width, height, fill="#100c09", outline="")
        unlocked = self._where.get("unlocked") or set()
        span_x = max(1, width - 80)
        span_y = max(1, height - 94)
        blob_x = span_x / 100 * 9
        blob_y = span_y / 100 * 9
        for xy in list(MAP_POS.values()) + list(PLACE_POS.values()):
            x, y = self._px(xy, width, height)
            canvas.create_oval(x - blob_x, y - blob_y, x + blob_x, y + blob_y, fill="#2a2118", outline="")
        seen = set()
        for left, neighbors in GRAPH.items():
            for right in neighbors:
                key = tuple(sorted((left, right)))
                if key in seen or left not in MAP_POS or right not in MAP_POS:
                    continue
                seen.add(key)
                x1, y1 = self._px(MAP_POS[left], width, height)
                x2, y2 = self._px(MAP_POS[right], width, height)
                canvas.create_line(x1, y1, x2, y2, fill="#5c4630", width=2)
        for place, hub in SPUR.items():
            if hub not in MAP_POS:
                continue
            x1, y1 = self._px(MAP_POS[hub], width, height)
            x2, y2 = self._px(PLACE_POS[place], width, height)
            canvas.create_line(x1, y1, x2, y2, fill="#5c4630", width=1, dash=(2, 3))
        selected = next((step for step in self._steps if step["id"] == self.selected_id), None)
        tip = None
        if selected is not None:
            rift, walk = self._arrow_points(selected)
            if len(walk) >= 2:
                flat = self._flat(walk, width, height)
                canvas.create_line(*flat, fill=GOLD, width=3)
                tip = flat[-4:]
            if len(rift) >= 2:
                flat = self._flat(rift, width, height)
                canvas.create_line(*flat, fill=GOLD, width=3 if tip is None else 2, dash=(7, 5))
                if tip is None:
                    tip = flat[-4:]
        for name, xy in MAP_POS.items():
            x, y = self._px(xy, width, height)
            fill = "#e4c17a" if name in unlocked else "#4a3d32"
            canvas.create_oval(x - 4, y - 4, x + 4, y + 4, fill=fill, outline="#100c09")
        ends = [self._end_xy(step) for step in self._steps]
        shared = {xy for xy in ends if xy is not None and ends.count(xy) > 1}
        used: dict[tuple[float, float], int] = {}
        self._marker_hits = []
        labels = []
        for step in self._steps:
            xy = self._end_xy(step)
            if xy is None:
                continue
            x, y = self._px(xy, width, height)
            slot = used.get(xy, 0)
            used[xy] = slot + 1
            if xy in shared:
                x += (slot - 0.5 * (ends.count(xy) - 1)) * 12
            chosen = step["id"] == self.selected_id
            radius = 8 if chosen else 5
            color = {"TALK": TALK, "FIGHT": FIGHT, "GO": GO}.get(step["kind"], DO)
            canvas.create_oval(x - radius, y - radius, x + radius, y + radius, fill=color, outline=CREAM if chosen else "#100c09", width=2 if chosen else 1)
            self._marker_hits.append((step["id"], x, y))
            labels.append((x, y + radius + 2, step.get("place") or step.get("name"), chosen))
        if tip:
            self._arrowhead(canvas, tip[0], tip[1], tip[2], tip[3])
        for x, y, label, chosen in labels:
            canvas.create_text(x, y, text=label, fill=CREAM if chosen else MUTED, font=("Segoe UI", 8, "bold" if chosen else "normal"), anchor="n")
        current = self._where.get("area") if self._where.get("known") and not self._where.get("crucible") else None
        if current in MAP_POS:
            x, y = self._px(MAP_POS[current], width, height)
            canvas.create_oval(x - 11, y - 11, x + 11, y + 11, outline=CREAM, width=2)
            canvas.create_polygon(x, y - 20, x - 6, y - 8, x + 6, y - 8, fill=CREAM, outline=CREAM)
            canvas.create_text(x, y - 24, text="You", fill=CREAM, font=("Segoe UI", 9, "bold"), anchor="s")
        canvas.create_text(16, 14, text="CAIRN", fill=GOLD, font=("Segoe UI", 11, "bold"), anchor="nw")
        canvas.create_text(width - 16, 16, text="N", fill=MUTED, font=("Segoe UI", 9, "bold"), anchor="ne")
        canvas.create_line(width - 22, 32, width - 22, 18, fill=MUTED, arrow="last", arrowshape=(8, 10, 4))
        canvas.create_text(
            16, height - 12, text=self._map_caption(selected),
            fill=GO, font=("Segoe UI", 9), anchor="sw", width=max(120, width - 32),
        )

    def _on_map_click(self, event) -> None:
        best = None
        best_distance = 18
        for quest_id, x, y in getattr(self, "_marker_hits", []):
            distance = math.hypot(event.x - x, event.y - y)
            if distance < best_distance:
                best = quest_id
                best_distance = distance
        if best is None or best == self.selected_id:
            return
        self.selected_id = best
        self.reload()

    def _message(self, text: str) -> None:
        tk.Label(
            self.inner, text=text, bg=BG, fg=MUTED, font=("Segoe UI", 10),
            wraplength=340, justify="left", anchor="w",
        ).pack(fill="x", padx=8, pady=12)

    def _card(self, step: dict) -> None:
        color = {"TALK": TALK, "FIGHT": FIGHT, "GO": GO}.get(step["kind"], DO)
        edge = GOLD if step["id"] == self.selected_id else CARD_EDGE
        shell = tk.Frame(self.inner, bg=edge, padx=1, pady=1)
        shell.pack(fill="x", padx=6, pady=2)
        card = tk.Frame(shell, bg=CARD, cursor="hand2")
        card.pack(fill="x")
        bar = tk.Frame(card, bg=color, width=5)
        bar.pack(side="left", fill="y")
        body = tk.Frame(card, bg=CARD, cursor="hand2")
        body.pack(side="left", fill="both", expand=True, padx=10, pady=5)
        top = tk.Frame(body, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text=step["kind"], bg=CARD, fg=color, font=("Segoe UI", 8, "bold")).pack(side="left")
        tk.Label(top, text=step["name"], bg=CARD, fg=GOLD, font=("Segoe UI", 11, "bold"), anchor="w").pack(side="left", padx=(8, 0))
        if step["place"]:
            tk.Label(body, text=step["place"].upper(), bg=CARD, fg=CREAM, font=("Segoe UI", 12, "bold"), anchor="w", justify="left", wraplength=330).pack(fill="x", pady=(2, 0))
        if step.get("route"):
            tk.Label(
                body, text=step["route"], bg=CARD, fg=GO, font=("Segoe UI", 9),
                anchor="w", justify="left", wraplength=320,
            ).pack(fill="x", pady=(4, 0))
        for line in step["lines"]:
            tk.Label(body, text=line, bg=CARD, fg=CREAM, font=("Segoe UI", 10), anchor="w", justify="left", wraplength=320).pack(fill="x", pady=(3, 0))
        if not step["aligned"]:
            tk.Label(body, text="Showing every step. The quest file did not line up cleanly.", bg=CARD, fg=DIM, font=("Segoe UI", 8), anchor="w", wraplength=330, justify="left").pack(fill="x", pady=(4, 0))
        if step["detail"] and step["id"] in self.expanded:
            tk.Label(body, text=step["detail"], bg=CARD, fg=MUTED, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=330).pack(fill="x", pady=(6, 0))
        self._bind_toggle(card, step["id"])

    def _bind_toggle(self, widget, quest_id: int) -> None:
        widget.bind("<Button-1>", lambda _event, qid=quest_id: self._toggle(qid))
        for child in widget.winfo_children():
            self._bind_toggle(child, quest_id)

    def _toggle(self, quest_id: int) -> None:
        if quest_id != self.selected_id:
            self.selected_id = quest_id
            self.reload()
            return
        if quest_id in self.expanded:
            self.expanded.remove(quest_id)
        else:
            self.expanded.add(quest_id)
        self.reload()

    def on_close(self) -> None:
        folder = self._current_character()
        character = ""
        if folder is not None:
            character = folder.name
        self.settings.update({
            "character": character,
            "difficulty": self.difficulty_var.get(),
            "always_on_top": bool(self.top_var.get()),
            "opacity": 1.0,
            "geometry": self.geometry(),
        })
        try:
            save_settings(self.settings)
        except OSError:
            pass
        self.destroy()


def dump() -> int:
    catalog = load_catalog()
    world = load_world()
    names = load_rift_names()
    spawns = load_spawns()
    print(f"catalog {len(catalog)} archives {len(quest_archives())} rift names {len(names)}")
    roots = find_save_roots()
    rows = characters(roots)
    if not rows:
        print("no characters")
        return 1
    for name, folder in rows:
        for difficulty in difficulties(folder):
            path = quest_file(folder, difficulty)
            quests = parse_gdd(path)
            where = read_where(folder, difficulty, world, names, spawns)
            steps = active_steps(catalog, quests)
            area = "Crucible" if where["crucible"] else (where["area"] or "unknown")
            print(
                f"\n{display_name(name)} / {difficulty} / {area} / "
                f"known={where['known']} / gates={len(where['unlocked'])} / "
                f"{len(quests)} stored / {len(steps)} active / {age_text(path)}"
            )
            print("  unlocked:", ", ".join(sorted(where["unlocked"])))
            for step in steps:
                place = step["place"] or "-"
                print(f"  [{step['kind']}] {step['area']} / {step['name']} / {place} / aligned={step['aligned']}")
                print(f"     {route_text(step, where)}")
                for line in step["lines"]:
                    print(f"     {line}")
    return 0


def main() -> None:
    if "--dump" in sys.argv:
        raise SystemExit(dump())
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    app = QuestFinder()
    app.mainloop()


if __name__ == "__main__":
    main()
