"""Changes that wait for the user's yes. A preview is kept apart from the models until it is applied."""

import json
import os
import re

import numpy as np

from . import render, store
from .store import Model, Part, UserError


def _path(preview_id: str):
    return store._folder("previews") / f"{preview_id}.preview"


def create(action: str, source: list[str], models: list[tuple[str, Model]], question: str, report: dict) -> str:
    """Keep the finished result under a preview id. `models` are (base name, model) pairs."""
    saved = [[base, store.save(m, base, "previews").model_id] for base, m in models]
    preview_id = f"{action}-{saved[0][1]}"
    data = {"action": action, "source": source, "models": saved, "question": question, "report": report}
    _path(preview_id).write_text(json.dumps(data), encoding="utf-8")
    return preview_id


def read(preview_id: str, action: str = "") -> dict:
    known = re.fullmatch(r"[a-z0-9_-]+", preview_id) and _path(preview_id).is_file()
    data = json.loads(_path(preview_id).read_text(encoding="utf-8")) if known else None
    if not data or action not in ("", data["action"]):
        raise UserError(f"Unknown preview_id {preview_id!r} . Call the tool without preview_id first.")
    return data


def apply(data: dict) -> list[str]:
    """Turn the previewed result into models and return their ids."""
    return [store.save(store.get(waiting, "previews"), base).model_id for base, waiting in data["models"]]


def without_forms_allowed() -> bool:
    """The operator vouches that the client itself asks before running these tools."""
    return os.environ.get("PRINT_PREP_CONFIRM") == "permission"


def picture(pieces: list[tuple[str, Model, np.ndarray]], views: list | None = None, planes: list | None = None) -> bytes:
    """Draw pieces side by side or pulled apart; each is (label, model, shift)."""
    parts = []
    for label, model, shift in pieces:
        mesh = model.merged().copy()
        mesh.apply_translation(shift)
        parts.append(Part(label, mesh))
    return render.render(Model(parts), views or ["iso", "iso_below"], show="parts", planes=planes)
