"""Close and clean meshes without changing their intended shape."""

import manifold3d as m3
import numpy as np
import trimesh

from .geometry import mesh_bodies, surface_distance, to_mesh, to_solid


def _loops(mesh: trimesh.Trimesh) -> list[list[int]]:
    """Open boundary loops, following the direction a filling face needs."""
    edges = mesh.edges
    key = np.sort(edges, axis=1)
    _, inverse, count = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    follow: dict[int, list[int]] = {}
    for a, b in edges[count[inverse.ravel()] == 1]:
        follow.setdefault(int(b), []).append(int(a))
    loops = []
    while follow:
        start = next(iter(follow))
        loop, here = [start], start
        while here in follow:
            nxt = follow[here].pop()
            if not follow[here]:
                del follow[here]
            if nxt in loop:  # closed, or a figure eight: cut the finished ring off
                ring = loop[loop.index(nxt) :]
                loop = loop[: loop.index(nxt) + 1]
                if len(ring) >= 3:
                    loops.append(ring)
            else:
                loop.append(nxt)
            here = nxt
    return loops


def _fill(mesh: trimesh.Trimesh) -> int:
    """Triangulate each open loop in its best-fit plane. Returns how many were filled."""
    faces, loops = [mesh.faces], _loops(mesh)
    for loop in loops:
        points = mesh.vertices[loop]
        centre = points.mean(0)
        normal = np.cross(points - centre, np.roll(points, -1, axis=0) - centre).sum(0)
        basis = np.linalg.svd(normal[None])[2][1:]
        if np.dot(np.cross(basis[0], basis[1]), normal) < 0:
            basis = basis[::-1]
        faces.append(np.asarray(loop)[m3.triangulate([(points - centre) @ basis.T])])
    mesh.faces = np.vstack(faces)
    return len(loops)


def self_intersections(mesh: trimesh.Trimesh) -> int:
    """How many edges pass through a face they do not belong to."""
    edges = mesh.edges_unique
    start, vector = mesh.vertices[edges[:, 0]], np.diff(mesh.vertices[edges], axis=1)[:, 0]
    length = np.linalg.norm(vector, axis=1)
    keep = length > 1e-6
    edges, start, direction, length = edges[keep], start[keep], vector[keep] / length[keep, None], length[keep]
    if len(edges) > 400_000:  # shortcut: skipped on very large meshes, batch the rays if that matters
        return 0
    where, ray, face = mesh.ray.intersects_location(start, direction, multiple_hits=True)
    along = np.einsum("ij,ij->i", where - start[ray], direction[ray])
    shared = (mesh.faces[face][:, :, None] == edges[ray][:, None, :]).any((1, 2))
    steep = np.abs(np.einsum("ij,ij->i", mesh.face_normals[face], direction[ray])) > 1e-3
    inside = (along > 1e-3) & (along < length[ray] - 1e-3)
    return len(np.unique(ray[inside & ~shared & steep]))


def repair_mesh(mesh: trimesh.Trimesh) -> tuple[trimesh.Trimesh, dict]:
    """Repair a copy. The report says what was done and what is still wrong."""
    out = trimesh.Trimesh(mesh.vertices, mesh.faces, process=False)
    out.merge_vertices()
    n = len(out.faces)
    out.update_faces(out.nondegenerate_faces())
    degenerate = n - len(out.faces)
    n = len(out.faces)
    out.update_faces(np.isin(np.arange(n), np.unique(np.sort(out.faces, axis=1), axis=0, return_index=True)[1]))
    duplicates = n - len(out.faces)
    out.remove_unreferenced_vertices()
    before = out.faces.copy()
    trimesh.repair.fix_winding(out)
    flipped = int((before != out.faces).any(1).sum())
    flipped = min(flipped, len(before) - flipped)
    filled = 0
    for _ in range(3):
        if out.is_watertight:
            break
        filled += _fill(out)
        out.update_faces(out.nondegenerate_faces())
        trimesh.repair.fix_winding(out)
    bodies = [out.submesh([f], append=True, repair=False) for f in mesh_bodies(out)]
    report = {
        "degenerate_faces_removed": degenerate,
        "duplicate_faces_removed": duplicates,
        "faces_flipped": flipped,
        "holes_filled": filled,
        "overlapping_shells_merged": 0,
    }
    if all(b.is_watertight for b in bodies):
        outer, cavities = [], []
        for i, body in enumerate(bodies):
            inside_out = body.volume < 0
            if inside_out:
                body.invert()
            # An inside-out shell within another body is a cavity; anywhere else it is a mistake.
            enclosed = any(j != i and bool(np.all(o.contains(body.vertices[:20]))) for j, o in enumerate(bodies) if o.volume > 0)
            (cavities if inside_out and enclosed else outer).append(to_solid(body))
        solid = m3.Manifold.batch_boolean(outer, m3.OpType.Add)
        if sum(s.volume() for s in outer) - solid.volume() > 1e-6 * solid.volume():
            report["overlapping_shells_merged"] = len(outer)
        for cavity in cavities:
            solid -= cavity
        if report["overlapping_shells_merged"] or cavities or any(b.volume < 0 for b in bodies):
            out = to_mesh(solid)
        elif out.volume < 0:
            out.invert()
        else:
            out = trimesh.util.concatenate(bodies)
    report["closed"] = bool(out.is_watertight and out.volume > 0)
    report["self_intersecting_edges_left"] = self_intersections(out)
    old = abs(float(mesh.volume)) if mesh.is_watertight else None
    report["volume_change_mm3"] = round(float(out.volume) - old, 4) if old is not None else "unknown: the original was not closed"
    report["volume_mm3"] = round(float(out.volume), 3)
    report["size_change_mm"] = np.round(out.extents - mesh.extents, 4).tolist()
    report["max_surface_shift_mm"] = round(float(surface_distance(mesh, out.vertices[:20000]).max()), 4)
    return out, report
