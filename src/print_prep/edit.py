"""Small, fixed changes to a shape: thicken a wall, remove a feature, resize a hole, scale."""

import manifold3d as m3
import numpy as np
import trimesh

from . import geometry
from .check import Rules, Setup, check
from .geometry import Region, to_mesh, to_solid
from .store import Model, Part, UserError


def _owner(model: Model, found: Region) -> int:
    """Index of the part a region belongs to; merged faces are in part order."""
    ends = np.cumsum([len(p.mesh.faces) for p in model.parts])
    return int(np.searchsorted(ends, found.faces[0], side="right"))


def _boundary(faces: np.ndarray) -> np.ndarray:
    """Directed edges that only one of the faces uses."""
    edges = faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    _, index, count = np.unique(np.sort(edges, axis=1), axis=0, return_index=True, return_counts=True)
    return edges[index[count == 1]]


def _slab(mesh: trimesh.Trimesh, faces: np.ndarray, normal: np.ndarray, out: float, back: float) -> m3.Manifold:
    """The flat face pulled `out` along its normal and `back` against it. Built from the face's own points, so it meets its neighbours exactly."""
    used, tri = np.unique(mesh.faces[faces], return_inverse=True)
    tri, n = tri.reshape(-1, 3), len(used)
    points, edges = mesh.vertices[used], _boundary(tri)
    a, b = edges.T
    sides = np.vstack([np.column_stack([a, a + n, b + n]), np.column_stack([a, b + n, b])])
    return to_solid(trimesh.Trimesh(np.vstack([points + out * normal, points - back * normal]), np.vstack([tri, tri[:, ::-1] + n, sides]), process=False))


def _thicken(mesh: trimesh.Trimesh, faces: np.ndarray, found: Region, wanted: float) -> tuple[m3.Manifold, dict]:
    if found.kind != "flat":
        raise UserError(f"{found.id} is not a flat face. Give the flat face of the wall; check_printability lists the faces of thin walls.")
    walls = geometry.thickness(mesh)
    here = walls["thickness"][np.isin(walls["faces"], faces)]
    if not len(here):
        raise UserError(f"No wall was found behind {found.id}.")
    now = float(np.median(here))
    if np.ptp(np.percentile(here, [2, 98])) > 0.1 * now:
        raise UserError(f"The material behind {found.id} is between {here.min():.2f} and {here.max():.2f} mm thick, so it is not one even wall. Choose another face.")
    if wanted <= now:
        raise UserError(f"The wall is already {now:.2f} mm thick.")
    normal = mesh.face_normals[faces].mean(0)
    each = (wanted - now) / 2
    return _slab(mesh, faces, normal / np.linalg.norm(normal), each, now + each), {"thickness_before_mm": round(now, 3), "thickness_after_mm": wanted}


def _hole(mesh: trimesh.Trimesh, found: Region) -> tuple[m3.Manifold, np.ndarray, np.ndarray, float]:
    """The empty space of a hole, its axis, the middle of its low end and its depth."""
    if found.kind != "hole":
        raise UserError(f"{found.id} is not a hole. inspect_model lists the holes.")
    faces = mesh.faces[found.faces]
    middle = np.array(found.info["centre"])
    axis = np.linalg.svd(mesh.face_normals[found.faces])[2][2]
    along = mesh.vertices[np.unique(_boundary(faces))] @ axis
    low, high = float(along.min()), float(along.max())
    if np.minimum(along - low, high - along).max() > 0.01:
        raise UserError(f"{found.id} ends on a slanted or curved surface, or crosses another hole. Only holes between flat faces can be changed.")
    return m3.Manifold.hull_points(mesh.vertices[np.unique(faces)].tolist()), axis, middle + axis * (low - middle @ axis), high - low


def _drill(axis: np.ndarray, start: np.ndarray, depth: float, diameter: float) -> m3.Manifold:
    basis = np.linalg.svd(axis[None])[2][1:]
    if np.cross(basis[0], basis[1]) @ axis < 0:
        basis = basis[::-1]
    sides = int(np.clip(np.ceil(np.pi * diameter / 0.3), 32, 256))
    # OrcaSlicer prints the polygon it gets, so the flats, not the corners, must keep the diameter.
    radius, extra = diameter / 2 / np.cos(np.pi / sides), 1e-3
    matrix = np.column_stack([basis[0], basis[1], axis, start - extra * axis])
    return m3.Manifold.cylinder(depth + 2 * extra, radius, radius, sides).transform(matrix.tolist())


def _shape_findings(model: Model, limits: Rules) -> list[dict]:
    return [f.as_dict() for f in check(model, limits, Setup(True), layers=False) if f.fix in ("geometry", "repair")][:10]


def edit(model: Model, action: str, region: str, value: float, limits: Rules) -> tuple[Model, dict]:
    """The changed model, not stored yet, and what changed in numbers."""
    solids, mesh, report = [to_solid(p.mesh) for p in model.parts], model.merged(), {}
    if action == "scale":
        if not 0.01 <= value <= 100:
            raise UserError("value must be the scale factor, from 0.01 to 100; 1.5 means 150 %.")
        after = [s.scale((value, value, value)) for s in solids]
        report["note"] = "holes, walls and joints were scaled too, so screws and magnets may no longer fit"
    else:
        found = geometry.region(model, region)
        i = _owner(model, found)
        after = list(solids)
        if action != "remove" and value <= 0:
            raise UserError("value must be the new size in mm.")
        added = None
        if action == "thicken":
            first = sum(len(p.mesh.faces) for p in model.parts[:i])  # measured inside its own part: a neighbour's face touches it
            added, report = _thicken(model.parts[i].mesh, found.faces - first, found, value)
        elif action == "resize_hole":
            space, axis, start, depth = _hole(mesh, found)
            new = _drill(axis, start, depth, value)
            if value < found.info["diameter"]:
                added = space
            report = {"diameter_before_mm": found.info["diameter"], "diameter_after_mm": value}
        elif found.kind == "hole":
            added = _hole(mesh, found)[0]
        elif found.solid is None:
            raise UserError(f"{region} is only a surface. Name a protrusion, body or hole.")
        else:
            after = [s - found.solid for s in after]
            if found.kind == "protrusion":  # its solid starts just above the face it stands on
                normal = np.array(geometry.region(model, found.info["from"]).info["normal"])
                after = [s - found.solid.translate((-2e-4 * normal).tolist()) for s in after]
            after = [s.simplify(1e-3) for s in after]
        if added is not None:
            after = [s + added if j == i else s - added for j, s in enumerate(after)]
        if action == "resize_hole":
            before = after[i].volume()
            after[i] -= new
            missing = 1 - (before - after[i].volume()) / (np.pi / 4 * (value**2 - (0 if added else found.info["diameter"] ** 2)) * depth)
            if missing > 0.05:
                report["warning"] = "the new hole breaks through a side wall or runs into another opening"
    parts = [Part(p.name, to_mesh(s), p.slot) for p, s in zip(model.parts, after) if s.volume() > 1e-6]
    if not parts:
        raise UserError("Nothing would be left of the model.")
    if abs(sum(s.volume() for s in after) - sum(s.volume() for s in solids)) < 1e-6:
        raise UserError("That changes nothing.")
    if not all(geometry.is_solid(p.mesh) for p in parts):
        raise UserError("The change would break the surface. Try another region or value.")
    out = Model(parts, model.model_id, "edit_model", model.materials, {}, model.notes)
    whole = out.merged()
    return out, report | {
        "size_mm": {"before": geometry._r(mesh.extents), "after": geometry._r(whole.extents)},
        "volume_mm3": {"before": round(float(mesh.volume), 2), "after": round(float(whole.volume), 2)},
        "bodies": {"before": len(geometry.mesh_bodies(mesh)), "after": len(geometry.mesh_bodies(whole))},
        "shape_findings": {"before": _shape_findings(model, limits), "after": _shape_findings(out, limits)},
    }
