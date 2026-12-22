"""Measure shapes: bodies, regions, holes, wall thickness, symmetry."""

from dataclasses import dataclass, field
from functools import lru_cache

import manifold3d as m3
import numpy as np
import trimesh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from . import store
from .store import Model, UserError

SMOOTH_DEG = 25  # neighbouring facets below this angle belong to one curved surface
MAX_REGIONS = 60


def to_solid(mesh: trimesh.Trimesh) -> m3.Manifold:
    """A manifold3d solid, or a UserError when the mesh is not a closed solid."""
    try:
        solid = m3.Manifold(m3.Mesh64(vert_properties=np.asarray(mesh.vertices, float), tri_verts=np.asarray(mesh.faces, np.uint64)))
        if solid.volume() > 0:
            return solid
    except m3.ManifoldError:
        pass
    raise UserError("The mesh is not a closed solid. Run repair_model first.")


def to_mesh(solid: m3.Manifold) -> trimesh.Trimesh:
    data = solid.to_mesh64()
    # process=True merges the duplicate vertices manifold keeps along seams
    return trimesh.Trimesh(data.vert_properties[:, :3], data.tri_verts.astype(np.int64), process=True)


def is_solid(mesh: trimesh.Trimesh) -> bool:
    try:
        to_solid(mesh)
    except UserError:
        return False
    return bool(mesh.is_watertight)


def union(model: Model) -> m3.Manifold:
    """All parts fused into one solid."""
    return m3.Manifold.batch_boolean([to_solid(p.mesh) for p in model.parts], m3.OpType.Add)


@dataclass
class Region:
    """A named piece of the surface (faces) or, for protrusions, of the volume."""

    id: str
    kind: str
    faces: np.ndarray
    info: dict = field(default_factory=dict)
    solid: m3.Manifold | None = None


def _r(values, digits: int = 3):
    out = np.round(np.asarray(values, float), digits) + 0.0
    return out.tolist()


def _group(n: int, pairs: np.ndarray) -> np.ndarray:
    if not len(pairs):
        return np.arange(n)
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n))
    return connected_components(graph, directed=False)[1]


def _fit_circle(xy: np.ndarray) -> tuple[np.ndarray, float, float]:
    a = np.column_stack([2 * xy, np.ones(len(xy))])
    sol = np.linalg.lstsq(a, (xy**2).sum(1), rcond=None)[0]
    centre, radius = sol[:2], float(np.sqrt(max(sol[2] + sol[:2] @ sol[:2], 0)))
    return centre, radius, float(np.abs(np.linalg.norm(xy - centre, axis=1) - radius).max())


def _cylinder(mesh: trimesh.Trimesh, faces: np.ndarray) -> dict | None:
    """Fit a cylinder to a smooth patch; None when it is some other shape."""
    normals, areas = mesh.face_normals[faces], mesh.area_faces[faces]
    _, sizes, axes = np.linalg.svd(normals * np.sqrt(areas)[:, None], full_matrices=False)
    if len(sizes) < 3 or sizes[2] > 0.02 * sizes[0] or sizes[1] < 0.1 * sizes[0]:
        return None
    axis = axes[2] * (1 if axes[2][np.abs(axes[2]).argmax()] > 0 else -1)
    basis = np.linalg.svd(axis[None])[2][1:]
    points = mesh.vertices[np.unique(mesh.faces[faces])]
    flat = points @ basis.T
    centre, radius, error = _fit_circle(flat)
    if radius <= 0 or error > max(0.02 * radius, 1e-3):
        return None
    angles = np.sort(np.arctan2(*(flat - centre).T[::-1]))
    gaps = np.diff(np.append(angles, angles[0] + 2 * np.pi))
    mids = mesh.triangles_center[faces] @ basis.T - centre
    concave = float(((normals @ basis.T) * mids).sum(1) @ areas) < 0
    along = points @ axis
    middle = centre @ basis + axis * (along.min() + along.max()) / 2
    return {
        "diameter": round(2 * radius, 3),
        "depth": round(float(np.ptp(along)), 3),
        "axis": _r(axis),
        "centre": _r(middle),
        "full": bool(gaps.max() < np.pi / 2),
        "concave": concave,
    }


def _segment(mesh: trimesh.Trimesh) -> np.ndarray:
    """Label faces so each label is one flat face or one smooth curved surface."""
    n, pairs = len(mesh.faces), mesh.face_adjacency
    angle = mesh.face_adjacency_angles
    facet = _group(n, pairs[angle < 1e-3])
    area = np.bincount(facet, mesh.area_faces)
    smooth = _group(n, pairs[angle < np.radians(SMOOTH_DEG)])
    # Inside a smooth patch, a facet far larger than its peers is a flat face that a fillet runs into.
    patch_of = np.zeros(len(area), int)
    patch_of[facet] = smooth
    order = np.lexsort((area, patch_of))
    starts = np.flatnonzero(np.r_[True, np.diff(patch_of[order]) > 0])
    counts = np.diff(np.r_[starts, len(order)])
    median = np.zeros(smooth.max() + 1)
    median[patch_of[order][starts]] = area[order][starts + (counts - 1) // 2]
    many = np.zeros(smooth.max() + 1, bool)
    many[patch_of[order][starts]] = counts > 2
    flat = ~many[patch_of] | (area > 4 * median[patch_of])
    keep = (angle < 1e-3) | ((angle < np.radians(SMOOTH_DEG)) & ~flat[facet[pairs[:, 0]]] & ~flat[facet[pairs[:, 1]]])
    return _group(n, pairs[keep])


def _protrusions(mesh: trimesh.Trimesh, body: np.ndarray, flats: list[Region]) -> list[Region]:
    """Solid pieces of one body that stick out past a flat face, such as feet, a stem or a boss."""
    solid = to_solid(mesh.submesh([body], append=True, repair=False))
    total, found = solid.volume(), []
    centres, normals = mesh.triangles_center, mesh.face_normals
    for flat in [f for f in flats if f.faces[0] in body][:24]:
        normal, offset = np.array(flat.info["normal"]), flat.info["offset"]
        for piece in solid.trim_by_plane(normal.tolist(), offset + 1e-4).decompose():
            volume = piece.volume()
            if not 1e-4 * total < volume < 0.8 * total:
                continue
            box = np.array(piece.bounding_box())
            shape = to_mesh(piece)
            cut = float(shape.area_faces[(shape.face_normals @ normal < -0.999) & (shape.triangles_center @ normal < offset + 1e-3)].sum())
            # A feature is narrower than the face it stands on; a slab of the body is not.
            if cut > flat.info["area"] or any(np.allclose(box, f.info["_box"], atol=1e-2) for f in found):
                continue
            near = body[((centres[body] > box[:3] - 1e-3) & (centres[body] < box[3:] + 1e-3)).all(1) & (centres[body] @ normal > offset + 1e-4)]
            if len(near):  # drop faces of a neighbour that reaches into this piece's box
                inside = piece.winding_number((centres[near] - normals[near] * 1e-3).tolist())
                near = near[np.abs(np.asarray(inside)) > 0.5]
            info = {"volume": round(volume, 3), "size": _r(box[3:] - box[:3]), "centre": _r((box[3:] + box[:3]) / 2), "from": flat, "_box": box}
            found.append(Region("", "protrusion", near, info, piece))
    return found


def _regions(mesh: trimesh.Trimesh, volumes: bool = True) -> list[Region]:
    labels = _segment(mesh)
    order = np.argsort(labels, kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(labels[order])) + 1)
    out: list[Region] = []
    for faces in groups:
        area = float(mesh.area_faces[faces].sum())
        centre = (mesh.triangles_center[faces] * mesh.area_faces[faces][:, None]).sum(0) / max(area, 1e-12)
        info = {"area": round(area, 3), "centre": _r(centre)}
        normals = mesh.face_normals[faces]
        if np.ptp(normals, axis=0).max() < 5e-3:
            normal = normals.mean(0) / np.linalg.norm(normals.mean(0))
            info |= {"normal": _r(normal, 5), "offset": float(normal @ centre)}
            out.append(Region("", "flat", faces, info))
            continue
        fit = _cylinder(mesh, faces)
        if fit is None:
            out.append(Region("", "curved", faces, info))
            continue
        full, concave = fit.pop("full"), fit.pop("concave")
        kind = ("hole" if concave else "cylinder") if full else ("fillet" if concave else "round")
        out.append(Region("", kind, faces, info | fit))
    out.sort(key=lambda r: (-round(r.info["area"], 1), *r.info["centre"]))
    flats, bodies = [r for r in out if r.kind == "flat"], mesh_bodies(mesh)
    if volumes and is_solid(mesh):
        pieces = [p for body in bodies[:20] for p in _protrusions(mesh, body, flats)]
        out += sorted(pieces, key=lambda f: (-round(f.info["volume"], 1), *f.info["centre"]))[:MAX_REGIONS]
    if len(bodies) > 1:
        for faces in bodies:
            sub = mesh.submesh([faces], append=True, repair=False)
            info = {"volume": round(abs(float(sub.volume)), 3), "size": _r(sub.extents), "centre": _r(sub.bounds.mean(0))}
            out.append(Region("", "body", faces, info, to_solid(sub) if is_solid(sub) else None))
    counts: dict[str, int] = {}
    names = {}
    for region in out:
        counts[region.kind] = counts.get(region.kind, 0) + 1
        region.id = names[id(region)] = f"{region.kind}-{counts[region.kind]}"
    for region in out:
        if "from" in region.info:
            region.info["from"] = names[id(region.info["from"])]
    return out


@lru_cache(maxsize=32)
def _cached_regions(model_id: str, stamp: tuple) -> list[Region]:
    return _regions(store.get(model_id).merged())


def regions(model: Model) -> list[Region]:
    """Named regions. Ids are fixed for a given model_id."""
    if not model.model_id:  # a candidate that is not stored: only the surface is needed
        return _regions(model.merged(), volumes=False)
    return _cached_regions(model.model_id, store.stamp(model.model_id))


def region(model: Model, region_id: str) -> Region:
    found = {r.id: r for r in regions(model)}
    if region_id not in found:
        raise UserError(f"Unknown region {region_id!r} in {model.model_id}. Call inspect_model for the ids of this model.")
    return found[region_id]


def mesh_bodies(mesh: trimesh.Trimesh) -> list[np.ndarray]:
    """Face indices of each connected shell, largest first."""
    labels = _group(len(mesh.faces), mesh.face_adjacency)
    groups = [np.flatnonzero(labels == i) for i in range(labels.max() + 1)]
    return sorted(groups, key=lambda f: (-round(float(mesh.area_faces[f].sum()), 3), int(f[0])))


def thickness(mesh: trimesh.Trimesh, samples: int = 6000) -> dict[str, np.ndarray]:
    """Wall thickness at points spread over the surface, by a ray to the opposite wall.

    Only hits on a roughly parallel opposite face count, so sharp edges are not read as thin walls.
    """
    points, faces = trimesh.sample.sample_surface(mesh, samples, seed=0)
    small = np.argsort(mesh.area_faces)[:samples]  # random points miss small features
    small = small[mesh.area_faces[small] > 1e-8]
    points, faces = np.vstack([points, mesh.triangles_center[small]]), np.r_[faces, small]
    normals, skip = mesh.face_normals[faces], max(1e-4, 1e-6 * mesh.scale)
    hit = mesh.ray.intersects_first(points - normals * skip, -normals)
    ok = hit >= 0
    points, faces, normals, hit = points[ok], faces[ok], normals[ok], hit[ok]
    facing = np.einsum("ij,ij->i", normals, mesh.face_normals[hit])
    ok = facing < -0.85
    points, faces, normals, hit, facing = points[ok], faces[ok], normals[ok], hit[ok], facing[ok]
    # Distance to the opposite plane along the ray, exact unlike embree's 32-bit hit distance.
    gap = np.einsum("ij,ij->i", mesh.triangles[hit, 0] - points, mesh.face_normals[hit]) / -facing
    ok = gap > 0
    return {"points": points[ok], "faces": faces[ok], "thickness": gap[ok]}


def symmetry(mesh: trimesh.Trimesh) -> list[str]:
    """Mirror planes through the middle of the bounding box, perpendicular to X, Y or Z."""
    points = np.vstack([mesh.vertices, trimesh.sample.sample_surface(mesh, 1500, seed=1)[0]])
    if len(points) > 6000:
        points = points[np.random.default_rng(0).choice(len(points), 6000, replace=False)]
    out = []
    for i, name in enumerate("XYZ"):
        mirrored = points.copy()
        mirrored[:, i] = mesh.bounds[:, i].sum() - mirrored[:, i]
        if surface_distance(mesh, mirrored).max() < 2e-3 * mesh.scale:
            out.append(name)
    return out


def surface_distance(mesh: trimesh.Trimesh, points: np.ndarray) -> np.ndarray:
    """Distance from each point to the nearest point of the surface."""
    out = np.empty(len(points))
    for start in range(0, len(points), 2000):
        chunk = points[start : start + 2000]
        out[start : start + 2000] = trimesh.proximity.closest_point(mesh, chunk)[1]
    return out


def centre_of_mass(mesh: trimesh.Trimesh) -> np.ndarray:
    return mesh.center_mass if mesh.is_watertight and abs(mesh.volume) > 1e-9 else mesh.convex_hull.center_mass


def nearest_region(model: Model, faces: np.ndarray) -> str:
    """Id of the surface region holding most of these faces."""
    best, score = "", 0
    wanted = np.unique(faces)
    for r in regions(model):
        if r.kind in ("protrusion", "body"):
            continue
        n = len(np.intersect1d(wanted, r.faces, assume_unique=True))
        if n > score:
            best, score = r.id, n
    return best


def inspect(model: Model) -> dict:
    """Everything Claude needs to know about a shape, as numbers."""
    mesh, found = model.merged(), regions(model)
    walls = thickness(mesh)["thickness"]
    listed = []
    for kind in ("body", "protrusion", "hole", "cylinder", "flat", "round", "fillet", "curved"):
        listed += [r for r in found if r.kind == kind][: 24 if kind in ("body", "protrusion", "hole") else 10]
    shown = [{"id": r.id, **{k: v for k, v in r.info.items() if k[0] != "_" and k != "offset"}} for r in listed]
    return {
        "model_id": model.model_id,
        "size_mm": _r(mesh.extents),
        "bounds_mm": _r(mesh.bounds),
        "volume_mm3": round(abs(float(mesh.volume)), 3) if mesh.is_watertight else None,
        "surface_area_mm2": round(float(mesh.area), 3),
        "triangles": len(mesh.faces),
        "bodies": len(mesh_bodies(mesh)),
        "parts": [{"name": p.name, "slot": p.slot} for p in model.parts],
        "watertight": bool(mesh.is_watertight),
        "mirror_symmetric_across": symmetry(mesh),
        "centre_of_mass_mm": _r(centre_of_mass(mesh)),
        "wall_thickness_mm": {
            **dict(zip(("min", "p5", "median", "p95"), _r(np.percentile(walls, [0, 5, 50, 95])))),
            "note": "ray to the opposite parallel wall; edges and tapers are left out",
        }
        if len(walls)
        else None,
        "regions": shown,
        "regions_not_listed": len(found) - len(shown),
    }


