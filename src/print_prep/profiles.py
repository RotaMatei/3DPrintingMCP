"""Read OrcaSlicer's bundled printer, process and filament presets.

Release builds of OrcaSlicer 2.5 ship each vendor as one binary `<vendor>.opc`
file. The layout follows PresetCacheFormat.cpp of OrcaSlicer v2.5.4.
"""

import json
import math
import struct
import zlib
from functools import lru_cache
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError

MAGIC = 0x4F52435A
CACHE_VERSION = 2
VECTOR = 0x4000
FLOAT, INT, STRING, PERCENT, FLOAT_OR_PERCENT, POINT, POINT3, BOOL, ENUM, POINT_GROUP, INT_GROUP = range(1, 12)
INT_NIL = 2**31 - 1
LIBRARY = "OrcaFilamentLibrary"  # filament parents shared by all vendors


class ProfileError(ToolError):
    """A preset or preset file that cannot be used."""


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def raw(self, n: int) -> bytes:
        end = self.pos + n
        if n < 0 or end > len(self.data):
            raise ProfileError("profile file is truncated")
        out = self.data[self.pos : end]
        self.pos = end
        return out

    def num(self, fmt: str):
        return struct.unpack("<" + fmt, self.raw(struct.calcsize("<" + fmt)))[0]

    def nums(self, fmt: str) -> list:
        n = self.num("Q")
        size = struct.calcsize("<" + fmt)
        return [v[0] if len(v) == 1 else v for v in struct.iter_unpack("<" + fmt, self.raw(n * size))]

    def text(self) -> str:
        return self.raw(self.num("Q")).decode("utf-8", "replace")

    def texts(self) -> list[str]:
        return [self.text() for _ in range(self.num("Q"))]


def _f(v: float) -> str:
    return "nil" if math.isnan(v) else f"{v:.10g}"


def _i(v: int) -> str:
    return "nil" if v == INT_NIL else str(v)


def _fp(v) -> str:
    return _f(v[0]) + ("%" if v[1] else "")


def _xy(v) -> str:
    return "x".join(_f(c) for c in v)


def _value(r: _Reader, kind: int, enums: list[str]):
    """One option value, written the way an OrcaSlicer JSON preset spells it."""
    base, vector = kind & ~VECTOR, bool(kind & VECTOR)
    if base == ENUM:
        out = []
        for _ in range(r.num("I")):
            idx = r.num("H")
            out.append(enums[idx] if idx else _i(r.num("i")))
        return out if vector else out[0]
    if base == POINT_GROUP:
        return [",".join(_xy(p) for p in r.nums("dd")) for _ in range(r.num("Q"))]
    if base == INT_GROUP:
        return [",".join(map(str, r.nums("i"))) for _ in range(r.num("Q"))]
    if base == STRING:
        return r.texts() if vector else r.text()
    codec = {
        FLOAT: ("d", _f),
        INT: ("i", _i),
        PERCENT: ("d", lambda v: _f(v) if math.isnan(v) else _f(v) + "%"),
        FLOAT_OR_PERCENT: ("d?", _fp),
        POINT: ("dd", _xy),
        POINT3: ("ddd", _xy),
        BOOL: ("B", lambda v: "nil" if v == 255 else str(v)),
    }.get(base)
    if codec is None:
        raise ProfileError(f"unknown option type {kind}")
    fmt, show = codec
    if vector:
        return [show(v) for v in r.nums(fmt)]
    return show(next(struct.iter_unpack("<" + fmt, r.raw(struct.calcsize("<" + fmt)))) if len(fmt) > 1 else r.num(fmt))


def _presets(r: _Reader, keys, types, enums) -> dict[str, dict]:
    out = {}
    for _ in range(r.num("I")):
        name, _path = r.text(), r.text()
        config = {}
        for _ in range(r.num("I")):
            idx = r.num("H")
            config[keys[idx]] = _value(r, types[idx], enums)
        out[name] = {
            "config": config,
            "inherits": r.text(),
            "includes": r.texts(),
            "description": r.text(),
            "instantiation": r.text() == "true",
            "setting_id": r.text(),
            "filament_id": r.text(),
            "renamed_from": r.texts(),
        }
    return out


def read_opc(path: Path) -> dict:
    """Parse one vendor file into its models and its process/filament/machine presets."""
    data = path.read_bytes()
    if len(data) < 20:
        raise ProfileError(f"{path.name} is too short to be a profile file")
    magic, version, size, crc = struct.unpack("<IIQI", data[:20])
    body = data[20:]
    if magic != MAGIC or version != CACHE_VERSION or size != len(body) or zlib.crc32(body) != crc:
        raise ProfileError(f"{path.name}: unsupported or damaged profile file (format {version}, expected {CACHE_VERSION})")
    r = _Reader(body)
    r.num("I")
    r.text(), r.text()
    keys, types, enums = r.texts(), r.nums("H"), r.texts()
    models = []
    for _ in range(r.num("Q")):
        for _ in range(6):  # map key, name, id, version, two URLs
            r.text()
        for _ in range(r.num("Q")):
            _id, name, _model_id = r.text(), r.text(), r.text()
            technology, _family = r.num("B"), r.text()
            variants, materials = r.texts(), r.texts()
            r.texts()
            for _ in range(9):
                r.text()
            if technology == 0:
                models.append({"name": name, "nozzles": variants, "materials": materials})
        r.texts(), r.texts()
    return {"models": models, **{k: _presets(r, keys, types, enums) for k in ("process", "filament", "machine")}}


class Profiles:
    """Presets of one OrcaSlicer installation, with inheritance resolved."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.vendor = lru_cache(maxsize=None)(self._vendor)

    def vendors(self) -> list[str]:
        return sorted(p.stem for p in self.folder.glob("*.opc") if p.stem != LIBRARY)

    def _vendor(self, name: str) -> dict:
        path = self.folder / f"{name}.opc"
        if name not in {p.stem for p in self.folder.glob("*.opc")}:
            raise ProfileError(f"no OrcaSlicer profiles for vendor {name!r}")
        return read_opc(path)

    def _find(self, vendor: str, kind: str, name: str) -> tuple[str, dict]:
        for source in (vendor, LIBRARY) if kind == "filament" else (vendor,):
            if name in self.vendor(source)[kind]:
                return source, self.vendor(source)[kind][name]
        raise ProfileError(f"{kind} preset {name!r} not found for {vendor}")

    def resolve(self, vendor: str, kind: str, name: str, _seen: tuple = ()) -> dict:
        """Flat settings of a preset: parent first, then includes, then its own."""
        if name in _seen:
            raise ProfileError(f"{kind} preset {name!r} inherits from itself")
        source, preset = self._find(vendor, kind, name)
        config: dict = {}
        for parent in filter(None, [preset["inherits"], *preset["includes"]]):
            config |= self.resolve(source, kind, parent, (*_seen, name))
        return config | preset["config"]

    def machines(self, vendor: str) -> list[dict]:
        """Printable machine presets, one per model and nozzle."""
        out = []
        for name, preset in self.vendor(vendor)["machine"].items():
            if preset["instantiation"]:
                cfg = self.resolve(vendor, "machine", name)
                out.append({"preset": name, "model": cfg.get("printer_model", ""), "nozzle": cfg.get("printer_variant", "")})
        return out

    def compatible(self, vendor: str, kind: str, machine: str) -> list[str]:
        """Presets that name this machine as compatible."""
        out = []
        for name, preset in self.vendor(vendor)[kind].items():
            if preset["instantiation"] and machine in self.resolve(vendor, kind, name).get("compatible_printers", []):
                out.append(name)
        return out


def write_preset(config: dict, kind: str, name: str, path: Path) -> Path:
    """Write flat settings as a JSON file OrcaSlicer's --load-settings accepts."""
    doc = {**config, "type": kind, "name": name, "from": "system", "instantiation": "true"}
    doc.pop("inherits", None)
    path.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    return path
