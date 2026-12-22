"""Give bodies and regions their own filament, and warn about bad combinations."""

import manifold3d as m3
import numpy as np

from . import geometry, store
from .check import LIMITS
from .printer import profiles
from .store import Model, Part, UserError

# Adhesion families of OrcaSlicer's Bambu Lab presets (filament_adhesiveness_category), for vendors that leave it out.
FAMILY = {"PLA": 100, "ABS": 200, "ASA": 200, "PETG": 300, "PCTG": 300, "PA": 400, "PC": 500, "TPU": 600, "PVA": 700, "HIPS": 700, "BVOH": 700, "PE": 900, "PP": 900}


def _one(config: dict, key: str, default: str = "") -> str:
    value = config.get(key) or default
    return value[0] if isinstance(value, list) else value


def facts(printer: dict, preset: str) -> dict:
    """The preset's type, temperatures and adhesion family."""
    config = profiles().resolve(printer["vendor"], "filament", preset)
    kind = _one(config, "filament_type", "?")
    family = _one(config, "filament_adhesiveness_category") or FAMILY.get(kind.split("-")[0], 0)
    nozzle = float(_one(config, "nozzle_temperature", "0"))
    return {
        "type": kind,
        "nozzle": nozzle,
        "low": float(_one(config, "nozzle_temperature_range_low") or nozzle),
        "high": float(_one(config, "nozzle_temperature_range_high") or nozzle),
        "bed": float(_one(config, "hot_plate_temp", "0")),
        "family": int(family) // 100,
    }


def find_filament(printer: dict, wanted: str) -> tuple[str, list[str]]:
    """Preset for what the user said ("TPU" or a full preset name), and the other presets that would match."""
    names = profiles().compatible(printer["vendor"], "filament", printer["machine"])
    exact = [n for n in names if n.lower() == wanted.lower()]
    if exact:
        return exact[0], []
    word = wanted.lower().strip()
    kinds = {n: facts(printer, n)["type"].lower() for n in names}
    hits = [n for n in names if kinds[n] == word] or [n for n in names if word and (word in n.lower() or kinds[n].startswith(word))]
    if not hits:
        raise UserError(f"No filament preset matching {wanted!r} for {printer['model']}. Types available: {', '.join(sorted({k.upper() for k in kinds.values()}))}")
    if printer["filament"] in hits:
        best = printer["filament"]
    else:
        best = next((n for n in hits if n.startswith("Generic")), hits[0])
    return best, [n for n in hits if n != best][:8]


def _touching(parts: list[Part]) -> set[tuple[int, int]]:
    """Slot pairs whose parts share a face."""
    solids, out = [geometry.to_solid(p.mesh) for p in parts], set()
    for i, a in enumerate(parts):
        for j in range(i):
            if a.slot != parts[j].slot and solids[i].min_gap(solids[j], 0.05) < 0.01:
                out.add((min(a.slot, parts[j].slot), max(a.slot, parts[j].slot)))
    return out


def warnings(model: Model, printer: dict) -> list[str]:
    """Combinations that print badly or not at all."""
    slots, out = sorted({p.slot for p in model.parts}), []
    known = {s: facts(printer, model.materials.get(s, printer["filament"])) for s in slots}
    if max(slots) > printer["slots"]:
        out.append(f"The model needs filament slot {max(slots)} but {printer['model']} is set up with {printer['slots']}. Use fewer materials, or print the parts separately and join them.")
    touching = _touching(model.parts)
    for i, a in enumerate(slots):
        for b in slots[i + 1 :]:
            x, y = known[a], known[b]
            pair = f"{x['type']} (slot {a}) and {y['type']} (slot {b})"
            if not (y["low"] <= x["nozzle"] <= y["high"] and x["low"] <= y["nozzle"] <= x["high"]):
                out.append(f"{pair} need incompatible nozzle temperatures: {x['nozzle']:.0f} and {y['nozzle']:.0f} C, each outside the other's range. OrcaSlicer refuses to slice this.")
            limit = LIMITS["bed_temperature_gap_c"]["value"]
            if abs(x["bed"] - y["bed"]) > limit:
                out.append(f"{pair} want very different bed temperatures: {x['bed']:.0f} and {y['bed']:.0f} C.")
            if (a, b) in touching and x["family"] != y["family"]:
                out.append(f"{pair} touch but belong to different adhesion families in the slicer's profiles, so they may bond poorly. An interlocking shape or a mechanical joint is safer. Only a real print can confirm the bond.")
    for s in slots:
        if known[s]["type"] == "TPU" and printer["slots"] > 1:
            out.append(f"Slot {s} is TPU. Soft filament often jams in filament changers, so check what this printer's changer accepts, or use a TPU made for it.")
    return out


def region_solid(model: Model, region: str, box: list[list[float]] | None) -> m3.Manifold:
    """The volume a region id or a box stands for."""
    if box:
        low, high = np.array(box, float)
        if box and not (high > low).all():
            raise UserError("box must be [[xmin, ymin, zmin], [xmax, ymax, zmax]]")
        return m3.Manifold.cube((high - low).tolist()).translate(low.tolist())
    found = geometry.region(model, region)
    if found.solid is None:
        raise UserError(f"{region} is only a surface. Use a body or protrusion id, or give a box around the piece.")
    return found.solid


def assign(model: Model, printer: dict, assignments: list[dict], rest: str, rest_colour: str = "") -> tuple[Model, dict]:
    """Cut the chosen regions into their own parts and set the filament of every part."""
    materials = {s: model.materials.get(s, printer["filament"]) for s in sorted({p.slot for p in model.parts})}
    others: dict[str, list[str]] = {}
    base_slot = model.parts[0].slot
    if rest:
        materials[base_slot], others[rest] = find_filament(printer, rest)
    named = {item.get("region") for item in assignments}  # they leave their old slot, which another part may then take
    parts = [(p.name, geometry.to_solid(p.mesh), 0 if p.name in named else p.slot) for p in model.parts]
    before = sum(s.volume() for _, s, _ in parts)
    colours = dict(model.notes.get("colours", {})) | ({str(base_slot): rest_colour} if rest_colour else {})
    for item in assignments:
        preset, others[item["material"]] = find_filament(printer, item["material"])
        slot = item.get("slot") or next((s for s, m in materials.items() if m == preset), max(materials) + 1)
        if slot in materials and materials[slot] != preset and any(s == slot for *_, s in parts):
            raise UserError(f"Slot {slot} already holds {materials[slot]}.")
        materials[slot] = preset
        if item.get("colour"):
            colours[str(slot)] = item["colour"]
        if any(n == item.get("region") for n, *_ in parts):
            parts = [(n, s, slot if n == item["region"] else old) for n, s, old in parts]
            continue
        area = region_solid(model, item.get("region", ""), item.get("box"))
        name, fresh, taken = item.get("region") or "box", [], 0.0
        for old, solid, old_slot in parts:
            piece = solid ^ area
            if piece.volume() < 1e-6:
                fresh.append((old, solid, old_slot))
                continue
            taken += piece.volume()
            left = solid - area
            if left.volume() > 1e-6 * solid.volume():
                fresh.append((old, left, old_slot))
            fresh.append((name, piece, slot))
        if not taken:
            raise UserError(f"{name} does not overlap the model.")
        parts = fresh
    out = [Part(n, geometry.to_mesh(s), slot) for n, s, slot in parts]
    used = {p.slot for p in out}
    new = store.save(Model(out, model.model_id, "assign_materials", {s: m for s, m in materials.items() if s in used}, {}, model.notes | ({"colours": colours} if colours else {})), model.model_id)
    return new, {
        "model_id": new.model_id,
        "parts": [{"name": p.name, "slot": p.slot, "filament": new.materials[p.slot], "volume_mm3": round(float(p.mesh.volume), 2)} for p in out],
        "volume_change_mm3": round(sum(float(p.mesh.volume) for p in out) - before, 4),
        "warnings": warnings(new, printer),
        "other_presets": {k: v for k, v in others.items() if v},
    }
