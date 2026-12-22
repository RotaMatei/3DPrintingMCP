"""Models and the printer choice, kept on disk so a session can resume."""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import trimesh
from mcp.server.mcpserver.exceptions import ToolError


class UserError(ToolError):
    """A problem the caller can fix; its message is shown as is."""


@dataclass
class Part:
    """One body of a model, printed with one filament slot."""

    name: str
    mesh: trimesh.Trimesh
    slot: int = 1


@dataclass
class Model:
    """An immutable step: tools that change geometry store a new one."""

    parts: list[Part]
    parent: str | None = None
    operation: str = "load"
    materials: dict[int, str] = field(default_factory=dict)  # slot -> filament preset
    settings: dict[str, str] = field(default_factory=dict)  # process overrides chosen by optimize_print
    notes: dict = field(default_factory=dict)
    model_id: str = ""

    def merged(self) -> trimesh.Trimesh:
        """All parts as one mesh, faces in part order."""
        if len(self.parts) == 1:
            return self.parts[0].mesh
        return trimesh.util.concatenate([p.mesh for p in self.parts])


def home() -> Path:
    path = Path(os.environ.get("PRINT_PREP_HOME") or Path.cwd() / ".print-prep").resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _folder(name: str) -> Path:
    path = home() / name
    path.mkdir(exist_ok=True)
    return path


def save(model: Model, base: str, where: str = "models") -> Model:
    """Store a model under the next free id for `base`. Changes waiting for the user go to where="previews"."""
    base = re.sub(r"[^a-z0-9]+", "-", re.sub(r"-\d+$", "", base.lower())).strip("-")[:24] or "model"
    folder, n = _folder(where), 1
    while True:
        try:
            (folder / f"{base}-{n}.json").touch(exist_ok=False)
            break
        except FileExistsError:
            n += 1
    model.model_id = f"{base}-{n}"
    arrays = {}
    for i, p in enumerate(model.parts):
        arrays[f"v{i}"], arrays[f"f{i}"] = np.asarray(p.mesh.vertices), np.asarray(p.mesh.faces)
    np.savez_compressed(folder / f"{model.model_id}.npz", **arrays)
    meta = {
        "parts": [{"name": p.name, "slot": p.slot} for p in model.parts],
        "parent": model.parent,
        "operation": model.operation,
        "materials": model.materials,
        "settings": model.settings,
        "notes": model.notes,
    }
    (folder / f"{model.model_id}.json").write_text(json.dumps(meta), encoding="utf-8")
    return model


def get(model_id: str, where: str = "models") -> Model:
    folder = _folder(where)
    known = sorted(p.stem for p in folder.glob("*.npz"))
    if model_id not in known:
        raise UserError(f"Unknown model_id {model_id!r}. Known: {', '.join(known[-20:]) or 'none, call load_model first'}")
    meta = json.loads((folder / f"{model_id}.json").read_text(encoding="utf-8"))
    with np.load(folder / f"{model_id}.npz", allow_pickle=False) as data:
        parts = [
            Part(p["name"], trimesh.Trimesh(data[f"v{i}"], data[f"f{i}"], process=False), p["slot"])
            for i, p in enumerate(meta["parts"])
        ]
    return Model(
        parts, meta["parent"], meta["operation"], {int(k): v for k, v in meta["materials"].items()}, meta["settings"], meta["notes"], model_id
    )


def stamp(model_id: str) -> tuple:
    """Identifies the stored file, so caches notice when a store is replaced."""
    path = _folder("models") / f"{model_id}.npz"
    return str(path), path.stat().st_mtime_ns


def load_printer() -> dict | None:
    path = home() / "printer.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def save_printer(printer: dict) -> None:
    (home() / "printer.json").write_text(json.dumps(printer, indent=1), encoding="utf-8")
