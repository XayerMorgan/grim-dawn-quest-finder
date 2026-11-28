"""Binary parsers for Grim Dawn ARC archives, QST2 quest files, GDD/GDC saves, and map.dat.

Read-only file parsing only — never injects into or modifies Grim Dawn.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

TAG_RE = re.compile(r"\{[^}]*\}")


def clean_text(text: str) -> str:
    """Strip Grim Dawn formatting tags and normalize whitespace."""
    text = text.replace("{^n}", "\n").replace("{^N}", "\n")
    text = TAG_RE.sub("", text)
    text = text.replace("\r", "")
    lines = [" ".join(line.split()) for line in text.split("\n")]
    return "\n".join(line for line in lines if line).strip()


def lz4_block_decompress(src: bytes, uncompressed_size: int) -> bytes:
    """Decompress one raw LZ4 block. Grim Dawn ARC parts use raw blocks, not frames."""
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
        dst += src[i : i + lit_len]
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
    """Read all entries from a Grim Dawn ARC v3 archive."""
    data = path.read_bytes()
    magic, version, entries, _records, rec_size, str_size, rec_off = struct.unpack_from("<7I", data, 0)
    if magic != 0x435241 or version != 3:
        raise ValueError(f"{path} is not an ARC v3 archive")
    headers_off = rec_off + rec_size + str_size
    files: dict[str, bytes] = {}
    for index in range(entries):
        off = headers_off + index * 44
        (
            entry_type,
            offset,
            csize,
            dsize,
            _hash,
            _time,
            parts,
            first_part,
            slen,
            soff,
        ) = struct.unpack_from("<5i q 4i", data, off)
        name = data[rec_off + rec_size + soff : rec_off + rec_size + soff + slen].decode("ascii", "replace")
        chunks: list[bytes] = []
        if entry_type == 1 and csize == dsize and parts <= 1:
            chunks.append(data[offset : offset + csize])
        else:
            for part in range(max(parts, 0)):
                poff, pcsize, pdsize = struct.unpack_from("<3i", data, rec_off + (first_part + part) * 12)
                raw = data[poff : poff + pcsize]
                if pcsize == pdsize:
                    chunks.append(raw)
                else:
                    chunks.append(lz4_block_decompress(raw, pdsize))
        files[name.replace("\\", "/")] = b"".join(chunks)
    return files


class GddReader:
    """XOR-stream reader for Grim Dawn .gdd and .gdc save files."""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.key = 0
        self.table = [0] * 256

    def _raw(self, size: int) -> bytes:
        if self.pos + size > len(self.data):
            raise EOFError("save file ended early")
        blob = self.data[self.pos : self.pos + size]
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
            raise ValueError(f"save block ended at {self.pos}, expected {end}")
        if self.next_int() != 0:
            raise ValueError("save block checksum was not 0")


def parse_gdd(path: Path) -> list[dict]:
    """Parse quests.gdd and return quest IDs with their task state lists."""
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
    """Return unlocked riftgate UIDs for Normal, Elite, and Ultimate from player.gdc."""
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


def spawn_uid(data: bytes) -> str:
    """Checkpoint UID at the end of map.dat. Empty when the save has no checkpoint."""
    pos = 0

    def take(size: int) -> bytes:
        nonlocal pos
        if size < 0 or pos + size > len(data):
            raise ValueError("map.dat was not recognized")
        blob = data[pos : pos + size]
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


def qst_strings(blob: bytes) -> list[str]:
    """Extract enUS strings from a QST2 quest file."""
    if blob[:4] != b"QST2" or len(blob) < 16:
        raise ValueError("not a QST2 quest file")
    pos = struct.unpack_from("<I", blob, 8)[0]
    locales = struct.unpack_from("<I", blob, pos)[0]
    pos += 4
    if locales != 1:
        raise ValueError("quest file has no single locale block")
    length = struct.unpack_from("<I", blob, pos)[0]
    pos += 4
    if blob[pos : pos + length] != b"enUS":
        raise ValueError("quest file has no enUS text")
    pos += length
    count = struct.unpack_from("<I", blob, pos)[0]
    pos += 4
    strings = []
    for _ in range(count):
        length = struct.unpack_from("<I", blob, pos)[0]
        pos += 4
        strings.append(blob[pos : pos + length].decode("utf-8", "replace"))
        pos += length
    return strings
