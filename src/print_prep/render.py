"""Draw models by casting one ray per pixel, so no GPU or window is needed."""

import io

import numpy as np
import trimesh
from PIL import Image, ImageDraw, ImageFont

from . import geometry
from .store import Model, UserError

VIEWS = {  # name: (azimuth, elevation) of the camera, in degrees
    "front": (-90, 0), "back": (90, 0), "left": (180, 0), "right": (0, 0), "top": (-90, 90), "bottom": (-90, -90),
    "iso": (-50, 30), "iso_back": (130, 30), "iso_below": (-50, -30),
}  # fmt: skip
BASE = (176, 190, 204)
PALETTE = [(230, 97, 1), (27, 120, 200), (0, 150, 110), (190, 60, 150), (215, 170, 0), (90, 90, 200), (140, 86, 40), (90, 160, 40)]
RED, CAP = (214, 40, 40), (245, 200, 110)


def _camera(view: str | list[float]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if isinstance(view, str):
        if view not in VIEWS:
            raise UserError(f"Unknown view {view!r}. Use one of {', '.join(VIEWS)} or [azimuth, elevation].")
        azimuth, elevation = VIEWS[view]
    else:
        azimuth, elevation = view
    a, e = np.radians(azimuth), np.radians(elevation)
    toward = np.array([np.cos(a) * np.cos(e), np.sin(a) * np.cos(e), np.sin(e)])
    right = np.array([-np.sin(a), np.cos(a), 0.0])
    return toward, right, np.cross(toward, right)


def _steps(points: np.ndarray, normals: np.ndarray, pixel: float, axis: int) -> np.ndarray:
    """Where a pixel lies in front of or behind the surface of the pixel before it, although both may face the same way."""
    a, b = (np.take(points, range(k, points.shape[axis] - 1 + k), axis) for k in (0, 1))
    m, n = (np.take(normals, range(k, points.shape[axis] - 1 + k), axis) for k in (0, 1))
    gap = b - a
    off = np.minimum(np.abs((gap * m).sum(2)), np.abs((gap * n).sum(2)))
    return off > np.maximum(0.5 * pixel, 0.2 * np.linalg.norm(gap, axis=2))  # the second limit keeps curved faces clean


def _draw(mesh: trimesh.Trimesh, colours: np.ndarray, labels: dict[str, np.ndarray], view, size: int, title: str, planes) -> Image.Image:
    toward, right, up = _camera(view)
    flat = np.column_stack([mesh.vertices @ right, mesh.vertices @ up])
    middle, span = (flat.min(0) + flat.max(0)) / 2, float(np.ptp(flat, axis=0).max()) * 1.12 or 1.0
    ticks = (np.arange(size) + 0.5) / size - 0.5
    u, v = np.meshgrid(ticks * span + middle[0], -ticks * span + middle[1])
    start = float((mesh.vertices @ toward).max()) + 1
    origins = u.ravel()[:, None] * right + v.ravel()[:, None] * up + start * toward
    hit = mesh.ray.intersects_first(origins, np.tile(-toward, (size * size, 1)))
    seen = hit >= 0
    pixels = np.full((size * size, 3), 255.0)
    normals = mesh.face_normals[hit[seen]]
    light = 0.45 + 0.4 * np.clip(normals @ toward, 0, 1) + 0.15 * np.clip(normals @ (up * 0.8 + right * 0.6), 0, 1)
    pixels[seen] = colours[hit[seen]] * light[:, None]
    grid = hit.reshape(size, size)
    depth = np.einsum("ij,ij->i", mesh.triangles[hit[seen], 0] - origins[seen], normals) / -(normals @ toward + 1e-12)
    points = np.zeros((size * size, 3))
    points[seen] = origins[seen] - depth[:, None] * toward
    edge = np.zeros((size, size), bool)  # outline where neighbouring pixels bend sharply or lie at another depth
    facing = np.where(seen[:, None], mesh.face_normals[hit], 0).reshape(size, size, 3)
    edge[:, 1:] |= (facing[:, 1:] * facing[:, :-1]).sum(2) < 0.9
    edge[1:] |= (facing[1:] * facing[:-1]).sum(2) < 0.9
    edge[:, 1:] |= _steps(points.reshape(size, size, 3), facing, span / size, 1)
    edge[1:] |= _steps(points.reshape(size, size, 3), facing, span / size, 0)
    edge &= (grid >= 0) | np.roll(grid >= 0, 1, 0) | np.roll(grid >= 0, 1, 1)
    pixels.reshape(size, size, 3)[edge] = (40, 44, 52)
    for normal, offset in planes:
        pixels[np.flatnonzero(seen)[np.abs(points[seen] @ np.asarray(normal) - offset) < span / size * 1.5]] = RED
    image = Image.fromarray(pixels.reshape(size, size, 3).clip(0, 255).astype(np.uint8))
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(max(13, size // 40))
    for name, faces in labels.items():
        rows, cols = np.nonzero(np.isin(grid, faces) & (grid >= 0))
        if len(rows) < 6:
            continue
        i = np.argmin((rows - rows.mean()) ** 2 + (cols - cols.mean()) ** 2)  # a pixel on the region itself
        box = draw.textbbox((cols[i], rows[i]), name, font=font, anchor="mm")
        draw.rectangle((box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2), fill="white", outline=(40, 44, 52))
        draw.text((cols[i], rows[i]), name, fill="black", font=font, anchor="mm")
    draw.text((6, 4), title, fill="black", font=font)
    return image


def render(
    model: Model,
    views: list | None = None,
    regions: list[str] | None = None,
    show: str = "",
    section: tuple[str, float] | None = None,
    planes: list[tuple] | None = None,
    overhang_deg: float = 60,
    line_width: float = 0.42,
    size: int = 560,
) -> bytes:
    """PNG with one tile per view. `show` is '', thin_walls, overhangs, materials or parts."""
    mesh, labels = model.merged(), {}
    colours = np.tile(np.array(BASE, float), (len(mesh.faces), 1))
    if show == "materials":
        slots = np.concatenate([np.full(len(p.mesh.faces), p.slot) for p in model.parts])
        chosen = {int(s): tuple(bytes.fromhex(c[1:])) for s, c in model.notes.get("colours", {}).items()}
        colours = np.array([chosen.get(s, PALETTE[(s - 1) % len(PALETTE)]) for s in slots], float)
        labels = {f"slot {s}": np.flatnonzero(slots == s) for s in np.unique(slots)}
    elif show == "parts":
        owner = np.repeat(np.arange(len(model.parts)), [len(p.mesh.faces) for p in model.parts])
        colours = np.array(PALETTE, float)[owner % len(PALETTE)]
        labels = {p.name: np.flatnonzero(owner == i) for i, p in enumerate(model.parts)}
    elif show == "overhangs":
        steep = (mesh.face_normals[:, 2] < -np.sin(np.radians(overhang_deg))) & (mesh.triangles_center[:, 2] > mesh.bounds[0, 2] + 0.05)
        colours[steep] = RED
    elif show == "thin_walls":
        walls = geometry.thickness(mesh)
        colours[np.unique(walls["faces"][walls["thickness"] < line_width])] = RED
    elif show:
        raise UserError("show must be thin_walls, overhangs or materials")
    for i, name in enumerate(regions or []):
        labels[name] = geometry.region(model, name).faces
        colours[labels[name]] = PALETTE[i % len(PALETTE)]
    views = views or ["iso", "front", "right", "bottom"]
    if section:
        axis, at = section
        if axis not in ("x", "y", "z"):
            raise UserError("section axis must be x, y or z")
        normal = np.eye(3)["xyz".index(axis)]
        kept = geometry.union(model).trim_by_plane((-normal).tolist(), -at)
        if kept.is_empty():
            raise UserError(f"The section plane {axis}={at} does not cross the model.")
        mesh, labels = geometry.to_mesh(kept), {}
        cap = (mesh.face_normals @ normal > 0.999) & (np.abs(mesh.triangles_center @ normal - at) < 1e-3)
        colours = np.where(cap[:, None], np.array(CAP, float), np.array(BASE, float))
        views = [{"x": "right", "y": "back", "z": "top"}[axis]]
    tiles = []
    for view in views[:6]:
        name = view if isinstance(view, str) else f"azimuth {view[0]:g}, elevation {view[1]:g}"
        title = f"section {section[0]}={section[1]:g}" if section else name
        tiles.append(_draw(mesh, colours, labels, view, size, title, planes or []))
    columns = min(len(tiles), 2)
    sheet = Image.new("RGB", (columns * size, -(-len(tiles) // columns) * size), "white")
    for i, tile in enumerate(tiles):
        sheet.paste(tile, (i % columns * size, i // columns * size))
    buffer = io.BytesIO()
    sheet.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()
