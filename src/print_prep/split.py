"""Cut a model into pieces that fit the printer or need less support."""

import manifold3d as m3
import numpy as np

from . import geometry
from .check import LIMITS, Rules
from .geometry import _r, to_mesh, to_solid
from .optimize import quick_score, resting_faces, turned
from .store import Model, Part, UserError

MAX_PIECES = 16


def _frame(normal: np.ndarray) -> np.ndarray:
    """Rotation whose third row is `normal`, so a cut becomes a horizontal slice."""
    rows = np.linalg.svd(normal[None])[2][1:]
    return np.vstack([rows, normal]) if np.linalg.det(np.vstack([rows, normal])) > 0 else np.vstack([rows[::-1], normal])


def _sub(model: Model, area: m3.Manifold) -> Model:
    """The part of the model inside `area`, materials kept."""
    parts = []
    for p in model.parts:
        solid = to_solid(p.mesh) ^ area
        if solid.volume() > 1e-6:
            parts.append(Part(p.name, to_mesh(solid), p.slot))
    return Model(parts, model.model_id, "split_model", model.materials, {}, {})


def _pieces(model: Model, sides: list[m3.Manifold]) -> list[Model]:
    """Connected pieces on each side of a cut."""
    out = []
    for side in sides:
        for piece in side.decompose():
            if piece.volume() < 1e-3:
                continue
            out.append(_sub(model, piece) if len(model.parts) > 1 else Model([Part(model.parts[0].name, to_mesh(piece), model.parts[0].slot)], model.model_id, "split_model", model.materials, {}, {}))
    return out


def by_plane(model: Model, normal, at: float) -> list[Model]:
    out = _pieces(model, list(geometry.union(model).split_by_plane(np.asarray(normal, float).tolist(), at)))
    if len(out) < 2:
        raise UserError("The plane does not cut the model.")
    return out


def by_region(model: Model, region_id: str) -> list[Model]:
    found = geometry.region(model, region_id)
    if found.solid is None:
        raise UserError(f"{region_id} is only a surface. Use a body or protrusion id, or cut with a plane.")
    whole = geometry.union(model)
    return _pieces(model, [whole - found.solid, whole ^ found.solid])


def _room(rules: Rules) -> np.ndarray:
    """Largest box edges a piece may have, longest first."""
    margin = LIMITS["bed_margin_mm"]["value"]
    return np.sort([*(np.ptp(np.array(rules.bed), axis=0) - margin), rules.height])[::-1]


def _cut_cost(solid: m3.Manifold, axis: int, at: float, spans: np.ndarray, line: float) -> tuple[int, int, int]:
    """How bad a cut is: thin material crossed, details crossed, separate outlines."""
    section = solid.transform(np.column_stack([_frame(np.eye(3)[axis]), np.zeros(3)]).tolist()).slice(at)
    if section.is_empty():
        return 2, 0, 0
    sturdy = section.offset(-1.5 * line, m3.JoinType.Miter).offset(1.5 * line, m3.JoinType.Miter)
    thin = section.area() - sturdy.area()
    crossed = int(((spans[:, 0, axis] < at + 1) & (spans[:, 1, axis] > at - 1)).sum())
    return int(thin > 0.05 * section.area()), crossed, len(section.decompose())


def to_fit(model: Model, rules: Rules) -> tuple[list[Model], list[dict]]:
    """Cut until every piece fits the printer, avoiding thin walls, holes and details."""
    if rules.bed is None:
        raise UserError("No printer is set, so the bed size is unknown. Call set_printer first.")
    room, mesh = _room(rules), model.merged()
    # Large flats and the outer skin span the whole part and would forbid every cut, so only smaller features count.
    spans = np.array([[mesh.triangles[r.faces].reshape(-1, 3).min(0), mesh.triangles[r.faces].reshape(-1, 3).max(0)] for r in geometry.regions(model) if r.kind not in ("body", "protrusion")])
    spans = spans[(np.ptp(spans, axis=1) < 0.5 * mesh.extents.max()).all(1)] if len(spans) else np.zeros((0, 2, 3))
    waiting, done, cuts = [model], [], []
    while waiting:
        piece = waiting.pop()
        box = piece.merged().bounds
        order = np.argsort(box[0] - box[1])
        extents = (box[1] - box[0])[order]
        if (extents <= room + 1e-6).all():
            done.append(piece)
            continue
        if len(waiting) + len(done) >= MAX_PIECES:
            raise UserError(f"More than {MAX_PIECES} pieces would be needed for this printer. Scale the model down or use a larger printer.")
        k = int(np.flatnonzero(extents > room + 1e-6)[0])
        axis, limit = int(order[k]), room[k]
        fewest, solid, best = int(np.ceil(extents[k] / limit)), geometry.union(piece), None
        for count in (fewest, fewest + 1):  # one more piece than needed, if that avoids a thin or detailed place
            low, high = max(box[0, axis] + 1, box[1, axis] - (count - 1) * limit), min(box[1, axis] - 1, box[0, axis] + limit)
            middle = box[0, axis] + extents[k] / count
            tried = min((_cut_cost(solid, axis, float(a), spans, rules.line_width), abs(a - middle), float(a)) for a in np.linspace(low, max(low, high), 21))
            if best is None or tried[0][:2] < best[0][:2]:
                best = tried
            if best[0][:2] == (0, 0):
                break
        cost, _, at = best
        cuts.append({"normal": np.eye(3)[axis].tolist(), "at": round(at, 3), "crosses_thin_walls": bool(cost[0]), "features_crossed": cost[1]})
        waiting += by_plane(piece, np.eye(3)[axis], at)
    if not cuts:
        raise UserError("The model already fits this printer, so nothing needs cutting.")
    return done, cuts


def best_rest(piece: Model, rules: Rules) -> tuple[float, str]:
    """Lowest rough support estimate over the ways the piece can stand, and that way."""
    return min(((quick_score(turned(piece, down), rules), name) for down, name in resting_faces(piece)), key=lambda s: s[0])


def for_supports(model: Model, rules: Rules) -> tuple[list[Model], list[dict], dict]:
    """The one cut along an existing flat face that lowers the support estimate most."""
    now, _ = best_rest(model, rules)
    seen, best = [], None
    for flat in [r for r in geometry.regions(model) if r.kind == "flat"][:40]:
        normal, at = np.array(flat.info["normal"]), flat.info["offset"]
        if normal[np.abs(normal).argmax()] < 0:
            normal, at = -normal, -at
        if any(n @ normal > 0.9999 and abs(a - at) < 0.05 for n, a in seen):
            continue
        seen.append((normal, at))
        if len(seen) > 16:
            break
        try:
            pieces = by_plane(model, normal, at)
        except UserError:
            continue
        if len(pieces) > 6:
            continue
        score = sum(best_rest(p, rules)[0] for p in pieces)
        if best is None or score < best[0]:
            best = (score, pieces, {"normal": _r(normal), "at": round(at, 3)})
    if best is None or now - best[0] < max(0.3 * now, 50):
        raise UserError(f"No single cut along a flat face clearly lowers the supports (rough estimate now {now:.0f} mm3). Turning the model with optimize_print is enough, or give a plane yourself.")
    return best[1], [best[2]], {"support_estimate_before_mm3": round(now), "support_estimate_after_mm3": round(best[0])}


def report(model: Model, pieces: list[Model], cuts: list[dict], rules: Rules) -> dict:
    out = []
    for p in pieces:
        score, name = best_rest(p, rules)
        mesh = p.merged()
        out.append({"size_mm": _r(mesh.extents), "volume_mm3": round(float(mesh.volume), 2), "lay_on_bed": name, "rough_support_estimate": round(score), "fits_printer": bool(rules.bed is None or (np.sort(mesh.extents)[::-1] <= _room(rules) + 1e-6).all())})
    total = geometry.union(model).volume()
    return {"cuts": cuts, "pieces": out, "volume_change_mm3": round(sum(p["volume_mm3"] for p in out) - total, 2)}
