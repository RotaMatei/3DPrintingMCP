"""Builds one part from a list of features with a CAD kernel. Runs as its own process: python -m print_prep.cad job.json folder

design.py is the only caller; it has already checked the job and replaced every expression by a number.
"""

import json
import sys
from pathlib import Path

import numpy as np
from build123d import (
    Align, Axis, Box, Compound, Cone, Cylinder, Edge, Face, GeomType, Part, Pos, Rot, Vector, Vertex, Wire,
    chamfer, export_step, extrude, fillet, offset, revolve,
)  # fmt: skip

UP = (Align.CENTER, Align.CENTER, Align.MIN)
TURNS = {"+z": (0, 0, 0), "-z": (180, 0, 0), "+x": (0, 90, 0), "-x": (0, -90, 0), "+y": (-90, 0, 0), "-y": (90, 0, 0)}
PLANES = {"xy": (lambda u, v: (u, v, 0), (0, 0, 1)), "xz": (lambda u, v: (u, 0, v), (0, 1, 0)), "yz": (lambda u, v: (0, u, v), (1, 0, 0))}
NEAR = 1.0  # mm: a point meant to pick an edge must be this close to it


class Problem(Exception):
    """Something about the design that the caller can change."""


def _polygon(points: list) -> Face:
    face = Face(Wire.make_polygon([Vector(*p) for p in points], close=True))
    if not face.is_valid or face.area < 1e-6:
        raise Problem("the outline crosses itself or has no area")
    return face


def _solid(f: dict):
    """The feature's own body at the origin."""
    kind = f["type"]
    if kind == "box":
        body = Box(*f["size"], align=UP)
        return fillet(body.edges().filter_by(Axis.Z), f["corner_radius"]) if f["corner_radius"] else body
    if kind == "cylinder":
        low, high = f["diameter"] / 2, f["top_diameter"] / 2 if f["top_diameter"] is not None else f["diameter"] / 2
        body = Cylinder(low, f["height"], align=UP) if low == high else Cone(low, high, f["height"], align=UP)
        return Rot(*TURNS[f["direction"]]) * body
    if kind == "extrude":
        lift, along = PLANES[f["plane"]]
        return extrude(_polygon([lift(*p) for p in f["points"]]), amount=f["height"], dir=along)
    if kind == "revolve":
        return revolve(_polygon([(r, 0, z) for r, z in f["points"]]), Axis.Z, f["angle"])
    raise Problem(f"unknown type {kind}")


def _hole(f: dict, reach: float):
    """The space a hole leaves, entering at the origin and running along +z."""
    depth = f["depth"] or reach
    body = Cylinder(f["diameter"] / 2, depth, align=UP)
    if f["counterbore"]:
        body += Cylinder(f["counterbore"]["diameter"] / 2, f["counterbore"]["depth"], align=UP)
    if f["countersink"]:
        wide = f["countersink"]["diameter"] / 2
        body += Cone(wide, 1e-4, (wide - 1e-4) / np.tan(np.radians(f["countersink"]["angle"] / 2)), align=UP)
    return Rot(*TURNS[f["direction"]]) * body


def _extreme(body, side: str) -> tuple[int, float]:
    axis, box = "xyz".index(side[1]), body.bounding_box()
    return axis, tuple(box.max if side[0] == "+" else box.min)[axis]


def _edges(body, f: dict) -> list[Edge]:
    found = list(body.edges())
    if f["parallel_to"]:
        i = "xyz".index(f["parallel_to"])
        found = [e for e in found if e.geom_type == GeomType.LINE and abs(tuple(e.tangent_at(0))[i]) > 0.9999]
    if f["side"]:
        i, level = _extreme(body, f["side"])
        found = [e for e in found if all(abs(tuple(e.position_at(t))[i] - level) < 1e-4 for t in (0, 0.3, 0.7, 1))]
    if f["near"] and found:
        chosen = []
        for point in f["near"]:
            gap, edge = min(((e.distance_to(Vertex(*point)), e) for e in found), key=lambda x: x[0])
            if gap > NEAR:
                raise Problem(f"no such edge within {NEAR:g} mm of {point}; the nearest is {gap:.1f} mm away")
            chosen += [edge] if edge not in chosen else []
        found = chosen
    if not found:
        raise Problem("no edge matches parallel_to, side and near")
    return found


def _shell(body, f: dict):
    faces = []
    for side in f["open"]:
        i, level = _extreme(body, side)
        found = [x for x in body.faces() if x.geom_type == GeomType.PLANE and abs(tuple(x.center())[i] - level) < 1e-4 and abs(tuple(x.normal_at())[i]) > 0.999]
        if not found:
            raise Problem(f"there is no flat face on the {side} side to open")
        faces += found
    return offset(body, amount=-f["thickness"], openings=faces or None) if faces else body - offset(body, amount=-f["thickness"])


def _tool(f: dict, reach: float):
    return _hole(f, reach) if f["type"] == "hole" else Rot(*f["rotate"]) * _solid(f)


def _change(body, f: dict):
    if f["type"] == "shell":
        return _shell(body, f)
    try:
        return (fillet if f["type"] == "round" else chamfer)(_edges(body, f), f["size"])
    except Problem:
        raise
    except Exception as error:
        raise Problem(f"{f['size']:g} mm does not fit on these edges. Use a smaller size or fewer edges") from error


def _volume(parts: dict) -> float:
    return sum(s.volume for body in parts.values() for s in body.solids())


def _step(parts: dict, f: dict) -> None:
    """Apply one feature: cuts go through every part made so far, everything else changes the feature's own part."""
    name, cuts = f["part"], f["type"] == "hole" or f.get("cut")
    if not parts and (cuts or "at" not in f):
        raise Problem("the first feature must add material")
    if "at" not in f:
        if name not in parts:
            raise Problem(f"the part {name!r} has nothing to change yet")
        parts[name] = _change(parts[name], f)
        return
    tool = _tool(f, 2 * max((b.bounding_box().diagonal for b in parts.values()), default=0))
    placed = [Pos(*at) * tool for at in f["at"]]
    if cuts:
        for key, body in list(parts.items()):
            parts[key] = body - placed
    elif name in parts:
        parts[name] = parts[name] + placed
    else:
        parts[name] = placed[0] + placed[1:] if placed[1:] else placed[0]


def build(features: list[dict]) -> tuple[dict[str, Part], float, dict]:
    """The parts by name, their joint volume and what each feature changed."""
    parts, volume, count, apart, changes = {}, 0.0, 0, [], {}
    for f in features:
        try:
            _step(parts, f)
            parts = {k: b for k, b in parts.items() if b.solids()}
            if not parts:
                raise Problem("nothing is left of the part")
            now, bodies = _volume(parts), sum(len(b.solids()) for b in parts.values())
            if abs(now - volume) < 1e-6:
                raise Problem("it changes nothing. Check its position and size")
            if bodies > max(count, 1):
                apart.append(f["id"])
            changes[f["id"]], volume, count = round(now - volume, 2), now, bodies
        except Problem as problem:
            raise Problem(f"Feature {f['id']!r}: {problem}.") from problem
        except Exception as error:  # the kernel raises many types on impossible shapes
            raise Problem(f"Feature {f['id']!r}: the CAD kernel could not build it ({type(error).__name__}).") from error
    bodies = list(parts.values())
    whole = bodies[0] + bodies[1:] if bodies[1:] else bodies[0]
    solids = sorted(whole.solids(), key=lambda s: -s.volume)
    if len(solids) > 1:
        loose = "; ".join(str([round(v, 1) for v in s.center()]) for s in solids[1:6])
        raise Problem(f"The part falls into {len(solids)} separate bodies. Look at {', '.join(apart[-8:])}: every piece must touch or overlap the rest. Loose near {loose}.")
    names = list(parts)
    for i, name in enumerate(names[:-1]):  # where parts overlap, the one that began later wins
        parts[name] = parts[name] - [parts[n] for n in names[i + 1 :]]
        if not parts[name].solids():
            raise Problem(f"Nothing is left of the part {name!r}: later parts cover it.")
    if not all(s.is_valid for body in parts.values() for s in body.solids()):
        raise Problem("The CAD kernel reports an invalid shape. Change the last rounded or hollowed feature.")
    return parts, sum(s.volume for s in solids), changes


def main() -> None:
    job, folder = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
    try:
        parts, volume, changes = build(job["features"])
    except Problem as problem:
        (folder / "result.json").write_text(json.dumps({"error": str(problem)}), encoding="utf-8")
        return
    arrays = {}
    for i, body in enumerate(parts.values()):
        points, faces = body.tessellate(0.01, 0.2)
        arrays |= {f"v{i}": np.array([tuple(p) for p in points]), f"f{i}": np.array(faces)}
    np.savez(folder / "mesh.npz", **arrays)
    if job["step"]:
        solids = []
        for name, body in parts.items():
            for solid in body.solids():
                solid.label = name if len(parts) > 1 else job["name"]
                solids.append(solid)
        export_step(Compound(children=solids, label=job["name"]), folder / "part.step")
    (folder / "result.json").write_text(json.dumps({"changes": changes, "volume": volume, "parts": list(parts)}), encoding="utf-8")


if __name__ == "__main__":
    main()
