"""Smooth surfaces while keeping the volume and the faces that must stay exact."""

import numpy as np
import trimesh
from scipy.sparse import coo_matrix, diags

from . import geometry
from .geometry import surface_distance, to_mesh, to_solid
from .repair import self_intersections
from .store import Model, Part, UserError

PASSES = {"light": 10, "medium": 30, "strong": 100}
KEPT = ("flat", "hole", "cylinder")
MAX_FACES = 200_000


def _free_faces(model: Model, wanted: list[str], keep_sharp: bool) -> tuple[np.ndarray, list[str]]:
    """Which faces may move, and the ids of the regions held in place."""
    mesh, found = model.merged(), [r for r in geometry.regions(model) if r.kind not in ("protrusion", "body")]
    free = np.zeros(len(mesh.faces), bool)
    for name in wanted:
        free[geometry.region(model, name).faces] = True
    if not wanted:
        free[:] = True
    kept = []
    if keep_sharp:
        for r in found:  # a tiny flat patch is a facet of a rough surface, not a face to keep
            if r.kind in KEPT and r.id not in wanted and free[r.faces].any() and (r.kind != "flat" or r.info["area"] > 0.01 * mesh.area):
                free[r.faces] = False
                kept.append(r.id)
    if not free.any():
        raise UserError("Nothing is left to smooth: every surface is a flat face or a hole that stays sharp. Name regions, or use keep_sharp=false if the user wants them rounded.")
    return free, kept


def _refined(mesh: trimesh.Trimesh, length: float) -> trimesh.Trimesh:
    """Splits long edges, so that coarse surfaces have points to move."""
    fine = to_mesh(to_solid(mesh).refine_to_length(length))
    return fine if len(fine.faces) <= MAX_FACES else mesh


def _smooth(mesh: trimesh.Trimesh, moves: np.ndarray, passes: int) -> trimesh.Trimesh:
    """Taubin smoothing of the vertices marked in `moves`, then an even offset that restores the volume."""
    edges, n = mesh.edges_unique, len(mesh.vertices)
    both = np.vstack([edges, edges[:, ::-1]])
    link = coo_matrix((np.ones(len(both)), (both[:, 0], both[:, 1])), shape=(n, n)).tocsr()
    average = diags(1 / np.maximum(np.asarray(link.sum(1)).ravel(), 1)) @ link
    points, volume = mesh.vertices.copy(), mesh.volume
    for _ in range(passes):
        # Only along the normal: sliding points sideways would fold the surface where they are unevenly spaced.
        normals = trimesh.Trimesh(points, mesh.faces, process=False).vertex_normals
        for factor in (0.5, -0.53):  # shrink, then grow a little more: removes roughness without shrinking the shape
            step = average @ points - points
            points[moves] += factor * ((step * normals).sum(1)[:, None] * normals)[moves]
    out = trimesh.Trimesh(points, mesh.faces, process=False)
    for _ in range(4):
        area = np.zeros(n)
        np.add.at(area, out.faces.ravel(), np.repeat(out.area_faces / 3, 3))
        shift = (volume - out.volume) / area[moves].sum()
        points = out.vertices.copy()
        points[moves] += shift * out.vertex_normals[moves]
        out = trimesh.Trimesh(points, mesh.faces, process=False)
    return out


def smooth(model: Model, regions: list[str], strength: str, keep_sharp: bool) -> tuple[Model, dict]:
    whole = model.merged()
    if len(whole.faces) > MAX_FACES:
        raise UserError(f"smooth_model handles up to {MAX_FACES:,} triangles; this model has {len(whole.faces):,}.")
    before = [to_solid(p.mesh) for p in model.parts]
    free, kept = _free_faces(model, regions, keep_sharp)
    fixed = whole.submesh([~free], append=True, repair=False) if not free.all() else None
    parts, deviation, crossings = [], 0.0, 0
    for i, p in enumerate(model.parts):
        fine = _refined(p.mesh, whole.scale / 30)
        moves = np.ones(len(fine.vertices), bool)
        if fixed is not None:
            moves &= surface_distance(fixed, fine.vertices) > 1e-4
        for j, other in enumerate(model.parts):  # surfaces shared with a neighbouring part must keep matching
            if j != i and before[i].min_gap(before[j], 1) < 1e-3:
                moves &= surface_distance(other.mesh, fine.vertices) > 1e-3
        if not moves.any():
            parts.append(p)
            continue
        new = _smooth(fine, moves, PASSES[strength])
        crossings += max(0, self_intersections(new) - self_intersections(p.mesh))
        if not geometry.is_solid(new):
            raise UserError("Smoothing this strongly breaks the surface. Use a lighter strength or fewer regions.")
        new = to_mesh(to_solid(new).simplify(1e-3))  # drops the points refining added on faces that stayed flat
        deviation = max(deviation, surface_distance(p.mesh, new.vertices).max(), surface_distance(new, p.mesh.vertices).max())
        parts.append(Part(p.name, new, p.slot))
    if crossings:
        raise UserError(f"Smoothing makes the surface cross itself in {crossings} places. Use a lighter strength or fewer regions.")
    out = Model(parts, model.model_id, "smooth_model", model.materials, {}, model.notes)
    old_volume, new_volume = float(whole.volume), float(out.merged().volume)
    return out, {
        "max_deviation_mm": round(float(deviation), 3),
        "volume_change_percent": round(100 * (new_volume / old_volume - 1), 3),
        "kept_sharp": kept[:20],
        "triangles": len(out.merged().faces),
    }
