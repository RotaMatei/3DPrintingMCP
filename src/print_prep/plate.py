"""Put several models on one plate, each with its own settings."""

from collections.abc import Iterable

from . import store
from .load import place
from .store import Model, Part, UserError

GAP = 10  # mm between the models as stored; OrcaSlicer decides the real positions


def is_plate(model: Model) -> bool:
    return "plate" in model.notes


def pieces(model: Model) -> list[Model]:
    """The separate objects to print: the models on a plate, or the model itself."""
    if not is_plate(model):
        return [model]
    out, at = [], 0
    for item in model.notes["plate"]:
        out.append(Model(model.parts[at : at + item["parts"]], materials=model.materials, settings=item["settings"], model_id=item["model_id"]))
        at += item["parts"]
    return out


def _slots(model: Model, materials: dict[int, tuple[str, str]], default: str) -> dict[int, int]:
    """Slot of this model -> slot on the plate. The same filament shares a slot, two colours in one model stay apart."""
    out: dict[int, int] = {}
    for slot in sorted({p.slot for p in model.parts}):
        preset = model.materials.get(slot, default), model.notes.get("colours", {}).get(str(slot), "")
        same = [s for s in [slot, *materials] if materials.get(s) == preset and s not in out.values()]
        new = same[0] if same else slot if slot not in materials else max(materials) + 1
        out[slot], materials[new] = new, preset
    return out


def combine(models: Iterable[Model], default: str) -> Model:
    materials: dict[int, tuple[str, str]] = {}
    parts: list[Part] = []
    items, x = [], 0.0
    for model in models:
        if is_plate(model):
            raise UserError(f"{model.model_id} is already a plate. Name the models on it instead: {', '.join(p.model_id for p in pieces(model))}.")
        slots = _slots(model, materials, default)
        moved = [Part(p.name, p.mesh.copy(), slots[p.slot]) for p in model.parts]
        place(moved)
        width = float(Model(moved).merged().extents[0])
        for p in moved:
            p.mesh.apply_translation((x + width / 2, 0, 0))
        x += width + GAP
        parts += moved
        items.append({"model_id": model.model_id, "parts": len(moved), "settings": model.settings})
    colours = {str(s): c for s, (_, c) in materials.items() if c}
    return store.save(Model(parts, None, "arrange_plate", {s: m for s, (m, _) in materials.items()}, {}, {"plate": items} | ({"colours": colours} if colours else {})), "plate")
