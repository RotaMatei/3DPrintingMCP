"""Find what would make a model fail to print, with numbers and limits."""

import json
from dataclasses import dataclass, field
from pathlib import Path

import manifold3d as m3
import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import LineString, Polygon

from . import geometry
from .geometry import _r
from .repair import repair_mesh
from .store import Model

LIMITS = json.loads(Path(__file__).with_name("limits.json").read_text(encoding="utf-8"))
MAX_LAYERS = 800
SEVERITY = {"error": 0, "warning": 1}


@dataclass
class Rules:
    """Limits in force: from the active printer profile, or the labelled defaults."""

    line_width: float = LIMITS["wall_thickness_mm"]["value"]
    layer_height: float = 0.2
    overhang_deg: float = LIMITS["overhang_angle_deg"]["value"]
    bridge: float = LIMITS["bridge_length_mm"]["value"]
    bed: list[tuple[float, float]] | None = None
    height: float | None = None
    source: str = "limits.json defaults, no printer set"


@dataclass
class Setup:
    """Slicer choices that remove some findings."""

    supports: bool = False
    brim: float = 0


@dataclass
class Finding:
    code: str
    severity: str
    message: str
    measured: float
    limit: float
    unit: str
    location: list
    fix: str  # supports | brim | repair | geometry | orientation
    regions: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        out = {k: v for k, v in self.__dict__.items() if v != []}
        out["measured"], out["limit"] = round(self.measured, 3), round(self.limit, 3)
        return out


def _shape(section: m3.CrossSection) -> shapely.Geometry:
    """Shapely area of a manifold3d cross-section, holes included."""
    out = Polygon()
    for poly in section.to_polygons():
        if len(poly) >= 3:
            out = out.symmetric_difference(Polygon(poly).buffer(0))
    return out


def _pieces(shape: shapely.Geometry) -> list[Polygon]:
    return [g for g in getattr(shape, "geoms", [shape]) if isinstance(g, Polygon) and g.area > 1e-6]


def _bridge_span(gap: Polygon, below: shapely.Geometry) -> float | None:
    """Longest line needed to cross `gap` when both ends rest on `below`; None if no direction does."""
    corners = np.array(gap.minimum_rotated_rectangle.exterior.coords) if gap.area > 1e-6 else np.zeros((2, 2))
    edges = np.diff(corners, axis=0)
    angles = {round(float(np.degrees(np.arctan2(y, x))) % 180, 2) for x, y in edges[:2]} | set(range(0, 180, 15))
    ground, best = below.buffer(0.02), None
    for angle in angles:
        turned = affinity.rotate(gap, -angle, origin=(0, 0))
        rest = affinity.rotate(ground, -angle, origin=(0, 0))
        x0, y0, x1, y1 = turned.bounds
        ys = np.linspace(y0, y1, 14)[1:-1]
        longest = 0.0
        for y in ys:
            crossing = turned.intersection(LineString([(x0 - 1, y), (x1 + 1, y)]))
            for line in getattr(crossing, "geoms", [crossing]):
                if line.length < 1e-6:
                    continue
                if not all(rest.intersects(shapely.Point(c)) for c in (line.coords[0], line.coords[-1])):
                    longest = np.inf
                longest = max(longest, line.length)
        if longest < np.inf and (best is None or longest < best):
            best = longest
    return best


def _hanging(solid: m3.Manifold, rules: Rules) -> list[dict]:
    """Walk the layers and record every area with too little below it."""
    top = solid.bounding_box()[5]
    step = max(rules.layer_height, top / MAX_LAYERS)
    reach = step * np.tan(np.radians(rules.overhang_deg)) + LIMITS["overhang_tolerance_mm"]["value"]
    found, below = [], None
    for i, z in enumerate(np.arange(step / 2, top, step)):
        layer = solid.slice(float(z))
        if below is not None:
            loose = layer - below.offset(reach, m3.JoinType.Round)
            if loose.area() > rules.line_width**2:
                under, full = _shape(below), _shape(layer)
                gaps = _pieces(full.difference(under))
                for piece in _pieces(_shape(loose)):
                    if piece.area < 0.02:
                        continue
                    host = next(p for p in sorted(_pieces(full), key=lambda p: p.distance(piece)))
                    gap = min(gaps, key=lambda g: g.distance(piece))
                    centre = piece.representative_point()
                    item = {"z": float(z - step / 2), "area": piece.area, "xy": (centre.x, centre.y), "shape": piece}
                    if not host.intersects(under):
                        found.append(item | {"kind": "island", "measured": float(z - step / 2)})
                        continue
                    span = _bridge_span(gap, under)
                    if span is not None:
                        if span > rules.bridge:
                            found.append(item | {"kind": "bridge", "measured": span})
                        continue
                    far = max(under.distance(shapely.Point(c)) for c in piece.exterior.coords)
                    found.append(item | {"kind": "overhang", "measured": float(np.degrees(np.arctan2(far, step)))})
        below = layer
    return found


def _merge(items: list[dict], step: float) -> list[dict]:
    """Join hits of the same kind that continue from one layer to the next."""
    groups: list[dict] = []
    for item in items:
        for g in reversed(groups):
            if g["kind"] == item["kind"] and item["z"] - g["top"] < 3 * step and g["shape"].distance(item["shape"]) < 2 * step + 1:
                g["top"], g["shape"] = item["z"], item["shape"]
                g["area"] += item["area"]
                if item["measured"] > g["measured"] and item["kind"] != "island":
                    g["measured"], g["xy"] = item["measured"], item["xy"]
                break
        else:
            groups.append(item | {"top": item["z"]})
    return groups


def contact_outline(solid: m3.Manifold, layer_height: float) -> shapely.Geometry:
    return _shape(solid.slice(solid.bounding_box()[2] + layer_height / 2))


def _stability(solid, mesh, rules: Rules, setup: Setup) -> list[Finding]:
    contact = contact_outline(solid, rules.layer_height)
    if contact.area < 1e-6:
        point = mesh.vertices[mesh.vertices[:, 2].argmin()]
        return [Finding("small_bed_contact", "error", "The part touches the bed at a point or edge only.", 0, LIMITS["bed_contact_mm2"]["value"], "mm2", _r(point), "orientation")]
    if setup.brim:
        contact = contact.buffer(setup.brim)
    hull, com, height = contact.convex_hull, geometry.centre_of_mass(mesh), float(mesh.extents[2])
    at, out = [*_r(contact.centroid.coords[0]), 0.0], []
    if contact.area < (limit := LIMITS["bed_contact_mm2"]["value"]):
        out.append(Finding("small_bed_contact", "warning", "Little first-layer area holds the part.", contact.area, limit, "mm2", at, "brim"))
    centre = shapely.Point(com[:2])
    lean = hull.exterior.distance(centre) if hull.contains(centre) else -hull.distance(centre)
    tilt = float(np.degrees(np.arctan2(lean, com[2])))
    if tilt < (limit := LIMITS["tip_angle_deg"]["value"]):
        word = "is outside" if tilt < 0 else "is close to the edge of"
        out.append(Finding("tips_over", "error" if tilt < 0 else "warning", f"The centre of mass {word} the area that touches the bed.", tilt, limit, "deg of tilt to topple", _r(com), "orientation"))
    rect = np.array(hull.minimum_rotated_rectangle.exterior.coords)
    base = float(np.linalg.norm(np.diff(rect, axis=0)[:2], axis=1).min())
    if height / base > (limit := LIMITS["height_to_base_ratio"]["value"]):
        out.append(Finding("tall_and_thin", "warning", f"{height:.1f} mm tall on a base {base:.1f} mm wide, so it may wobble or come loose.", height / base, limit, "height/base", at, "brim"))
    return out


def bed_angle(mesh, rules: Rules) -> int | None:
    """Turn about z, in degrees, at which the part fits the bed; None when none does."""
    if rules.bed is None:
        return 0
    hull = shapely.MultiPoint(mesh.vertices[:, :2]).convex_hull
    bed = Polygon(rules.bed).buffer(1e-6)
    middle = bed.envelope.centroid
    for angle in (0, 90, *range(15, 180, 15)):
        turned = affinity.rotate(hull, angle, origin=(0, 0))
        box = turned.envelope.centroid
        if bed.contains(affinity.translate(turned, middle.x - box.x, middle.y - box.y)):
            return angle
    return None


def _thin(model: Model, mesh, rules: Rules) -> list[Finding]:
    walls = geometry.thickness(mesh)
    if not len(walls["thickness"]):
        return []
    flat = np.abs(mesh.face_normals[walls["faces"]][:, 2]) > 0.7  # sheets lying flat are built from layers, not lines
    out = []
    for mask, limit, what, unit in (
        (~flat, rules.line_width, "thinner than one printed line", "mm (line width)"),
        (flat, rules.layer_height, "thinner than one layer", "mm (layer height)"),
    ):
        thin = mask & (walls["thickness"] < limit * 0.999)
        if thin.any():
            i = np.flatnonzero(thin)[walls["thickness"][thin].argmin()]
            hit = np.unique(walls["faces"][thin])
            names = [r.id for r in geometry.regions(model) if r.kind not in ("protrusion", "body") and np.isin(hit, r.faces).any()]
            out.append(Finding("thin_wall", "error", f"Walls or details {what}.", float(walls["thickness"][i]), limit, unit, _r(walls["points"][i]), "geometry", names[:12]))
    return out


def check(model: Model, rules: Rules, setup: Setup | None = None, layers: bool = True) -> list[Finding]:
    """All findings for the model as it currently stands on the bed, worst first."""
    setup, mesh, out = setup or Setup(), model.merged(), []
    solids = []
    for part in model.parts:
        if geometry.is_solid(part.mesh):
            solids.append(geometry.to_solid(part.mesh))
            continue
        edges = np.sort(part.mesh.edges, axis=1)
        _, first, count = np.unique(edges, axis=0, return_index=True, return_counts=True)
        bad = first[count != 2]
        where = part.mesh.vertices[edges[bad[0]]].mean(0) if len(bad) else part.mesh.bounds.mean(0)
        out.append(Finding("non_manifold", "error", f"{part.name}: the surface is open, doubled or inside out.", len(bad), 0, "edges without exactly two faces", _r(where), "repair"))
        fixed, _ = repair_mesh(part.mesh)
        if geometry.is_solid(fixed):
            solids.append(geometry.to_solid(fixed))
    out += _thin(model, mesh, rules)
    for r in geometry.regions(model):
        if r.kind == "hole" and abs(r.info["axis"][2]) > 0.9 and r.info["diameter"] < LIMITS["small_hole_diameter_mm"]["value"]:
            out.append(Finding("small_hole", "warning", "A hole this small may close up.", r.info["diameter"], LIMITS["small_hole_diameter_mm"]["value"], "mm", r.info["centre"], "geometry", [r.id]))
    if solids:
        solid = m3.Manifold.batch_boolean(solids, m3.OpType.Add)
        solid = solid.translate((0, 0, -solid.bounding_box()[2]))
        out += _stability(solid, mesh, rules, setup)
        if layers and not setup.supports:
            step = max(rules.layer_height, solid.bounding_box()[5] / MAX_LAYERS)
            text = {
                "island": ("floating_island", "error", "Starts in mid-air at this height.", 0, "mm above the bed"),
                "bridge": ("long_bridge", "warning", "A bridge between two supports is long and may sag.", rules.bridge, "mm"),
                "overhang": ("overhang", "warning", "Leans out too far to print without support.", rules.overhang_deg, "deg from vertical"),
            }
            for g in _merge(_hanging(solid, rules), step):
                code, severity, message, limit, unit = text[g["kind"]]
                out.append(Finding(code, severity, f"{message} Unsupported area {g['area']:.1f} mm2.", g["measured"], limit, unit, _r([*g["xy"], g["z"]]), "supports"))
    height = float(mesh.extents[2])
    if rules.height is not None and height > rules.height:
        out.append(Finding("exceeds_build_volume", "error", "Taller than the printer can print.", height, rules.height, "mm", _r(mesh.bounds.mean(0)), "geometry"))
    if bed_angle(mesh, rules) is None:
        size = float(np.ptp(np.array(rules.bed), axis=0).max())
        out.append(Finding("exceeds_build_volume", "error", "Does not fit the bed at any rotation.", float(mesh.extents[:2].max()), size, "mm", _r(mesh.bounds.mean(0)), "geometry"))
    return sorted(out, key=lambda f: SEVERITY[f.severity])
