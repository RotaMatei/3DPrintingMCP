"""Joints between two pieces that share a flat face, and the coupon that measures the clearance they need."""

import manifold3d as m3
import numpy as np
import shapely
import shapely.affinity
from shapely.geometry import Polygon, box

from . import geometry
from .check import LIMITS, Rules, _shape
from .geometry import _r, to_mesh, to_solid
from .materials import facts
from .optimize import lies_flat, quick_score, resting_faces, turned
from .store import Model, Part, UserError

WALL = LIMITS["joint_wall_mm"]["value"]
SNAP, SCREWS = LIMITS["snap_fit"], LIMITS["screws"]["sizes"]
KINDS = ("pins", "dovetail", "snap_fit", "screw", "heat_set_insert", "magnet")


# --- snap-fit arithmetic -------------------------------------------------------


def snap_fit(length: float, thickness: float, width: float, undercut: float, modulus: float, friction: float = 0.6, angle: float = 30) -> dict:
    """Strain at the root, force to bend the arm, and force to push the joint together (N, mm, MPa)."""
    strain = 3 * thickness * undercut / (2 * length**2)
    bend = width * thickness**2 * modulus * strain / (6 * length)
    slope = np.tan(np.radians(angle))
    push = bend * (friction + slope) / (1 - friction * slope) if friction * slope < 1 else float("inf")
    return {"strain": strain, "bend_force_n": bend, "push_force_n": push}


def allowable_strain(material: str, repeated: bool) -> tuple[float, dict]:
    data = SNAP["materials"].get(material.upper().replace("/", "-"))
    if data is None:
        raise UserError(f"There is no sourced strain limit for {material}, so a snap-fit cannot be checked. Known: {', '.join(SNAP['materials'])}. Use screws, pins or a dovetail.")
    return data["strain"] * (SNAP["repeated_use_factor"] if repeated else 1), data


def require_safe(length: float, thickness: float, undercut: float, allowed: float, material: str) -> None:
    """Refuse an overstrained arm and say which change would fix it."""
    strain = 3 * thickness * undercut / (2 * length**2)
    if strain > allowed * 1.0001:
        raise UserError(
            f"This clip would break: strain {strain:.2%} is above the {allowed:.2%} allowed for {material}. Change one of: "
            f"length to at least {np.ceil(10 * np.sqrt(1.5 * thickness * undercut / allowed)) / 10:.1f} mm, "
            f"thickness to at most {np.floor(100 * allowed * length**2 / (1.5 * undercut)) / 100:.2f} mm, "
            f"or undercut to at most {np.floor(100 * allowed * length**2 / (1.5 * thickness)) / 100:.2f} mm."
        )


# --- the shared face ------------------------------------------------------------


class Joint:
    """Both pieces in a frame where the shared face is z = 0, A is below and B above."""

    def __init__(self, a: Model, b: Model):
        best = None
        flats = [[r for r in geometry.regions(m) if r.kind == "flat"] for m in (a, b)]
        meshes = a.merged(), b.merged()
        for fa in flats[0]:
            for fb in flats[1]:
                n = np.array(fa.info["normal"])
                if n @ np.array(fb.info["normal"]) > -0.9999 or abs(fa.info["offset"] + fb.info["offset"]) > 0.05:
                    continue
                basis = np.linalg.svd(n[None])[2][1:]
                shared = self._flat(meshes[0], fa.faces, basis).intersection(self._flat(meshes[1], fb.faces, basis))
                if shared.area > 1 and (best is None or shared.area > best[0].area):
                    best = shared, n, basis, fa.info["offset"]
        if best is None:
            raise UserError("The two pieces do not share a flat face where they are now. Use pieces from split_model, before optimize_print turns them.")
        shared, n, basis, offset = best
        corners = np.array(shared.minimum_rotated_rectangle.exterior.coords)
        edges = np.diff(corners, axis=0)[:2]
        long = edges[np.linalg.norm(edges, axis=1).argmax()]
        x = basis.T @ (long / np.linalg.norm(long))
        x = np.round(x, 9) / np.linalg.norm(np.round(x, 9))
        self.axes = np.vstack([x, np.cross(n, x), n])  # rows: joint x (long side), y, z (from A into B)
        self.origin = basis.T @ np.array(shared.centroid.coords[0]) + n * offset
        self.a, self.b = (geometry.union(m).transform(np.column_stack([self.axes, -self.axes @ self.origin]).tolist()) for m in (a, b))
        self.shared = shapely.affinity.affine_transform(shared, [*(self.axes[:2] @ basis.T).ravel(), *(-self.axes[:2] @ self.origin)])

    @staticmethod
    def _flat(mesh, faces, basis) -> shapely.Geometry:
        return shapely.union_all([Polygon(t) for t in mesh.triangles[faces] @ basis.T])

    def back(self, solid: m3.Manifold) -> m3.Manifold:
        """From the joint's frame to the model's."""
        return solid.transform(np.column_stack([self.axes.T, self.origin]).tolist())

    def room(self, side: str, depth: float) -> shapely.Geometry:
        """Outline that stays inside the piece from the shared face down to `depth`."""
        solid, sign, out = (self.a, -1, self.shared) if side == "a" else (self.b, 1, self.shared)
        for z in np.linspace(0.02, depth, max(3, int(depth) + 1)):
            out = out.intersection(_shape(solid.slice(float(sign * z))))
        return out


def _apart(room: shapely.Geometry, least: float, single: bool = False) -> list[tuple[float, float]]:
    """The two points of `room` farthest apart, or the middle one when a single point will do."""
    if room.is_empty:
        return []
    x0, y0, x1, y1 = room.bounds
    xs, ys = np.meshgrid(np.linspace(x0, x1, 41), np.linspace(y0, y1, 41))
    points = np.column_stack([xs.ravel(), ys.ravel()])
    points = points[shapely.contains_xy(room.buffer(1e-6), points[:, 0], points[:, 1])]
    if len(points):
        middle = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
        first = points[np.linalg.norm(points - middle, axis=1).argmax()]
        far = np.linalg.norm(points - first, axis=1)
        # Of the points almost as far, take the most opposite one, so the pair stays balanced.
        near = points[far > 0.999 * far.max()]
        second = near[np.linalg.norm(near + first - 2 * middle, axis=1).argmin()]
        if np.linalg.norm(second - first) >= least:
            return [tuple(first), tuple(second)]
    if single:
        centre = room.representative_point() if not room.contains(room.centroid) else room.centroid
        return [(centre.x, centre.y)]
    return []


def _rod(d: float, z0: float, z1: float, at=(0, 0)) -> m3.Manifold:
    return m3.Manifold.cylinder(z1 - z0, d / 2, d / 2, 64).translate((*at, z0))


def _no_room(what: str, need: str) -> UserError:
    return UserError(f"The shared face is too small for {what}: {need}. Use a smaller size, another joint, or another cut.")


# --- joints: each returns (cut from A, add to A, cut from B, loose parts, details) ------------


def _pins(j: Joint, gap: float, size: float) -> tuple:
    for d in [size] if size else (8, 6, 5, 4, 3):
        depth = 1.5 * d
        inset = d / 2 + gap + WALL
        spots = _apart(j.room("a", depth + WALL).intersection(j.room("b", depth + WALL)).buffer(-inset), 2 * d)
        if spots:
            break
    else:
        raise _no_room("two alignment pins", f"each needs {d + 2 * (gap + WALL):.1f} mm of width and {depth + WALL:.1f} mm of depth in both pieces")
    holes, pins = m3.Manifold(), []
    length = depth - 0.5  # leaves half a millimetre for burrs and glue
    for x, y in spots:
        holes += _rod(d + 2 * gap, -depth, depth, (x, y))
        pin = _rod(d, -length + 0.5, length - 0.5) + m3.Manifold.cylinder(0.5, d / 2, d / 2 - 0.5, 64).translate((0, 0, length - 0.5)) + m3.Manifold.cylinder(0.5, d / 2 - 0.5, d / 2, 64).translate((0, 0, -length))
        pins.append(pin.trim_by_plane((0, 1, 0), -0.35 * d).translate((x, y, 0)))  # one flat side to print on
    details = {"pins": 2, "pin_diameter_mm": d, "hole_diameter_mm": round(d + 2 * gap, 3), "hole_depth_mm": depth, "loose_part": "print the pins lying on their flat side, so the layers run along them"}
    return holes, None, holes, pins, details


def _dovetail(j: Joint, gap: float, size: float) -> tuple:
    x0, y0, x1, y1 = j.shared.bounds
    slope = np.tan(np.radians(15))
    for w in [size] if size else [w for w in (20, 15, 12, 10, 8, 6) if w <= 0.6 * (x1 - x0)]:
        h = float(np.clip(w / 2, 3, 8))
        wide = w + 2 * h * slope
        for x in sorted(np.linspace(x0, x1, 21), key=lambda v: abs(v - (x0 + x1) / 2)):
            def strip(half):
                return box(x - half, y0, x + half, y1)
            need = wide / 2 + gap + WALL
            if x - need < x0 or x + need > x1:
                continue
            above, below = j.room("b", h + gap + WALL), j.room("a", 1)
            if above.intersection(strip(need)).area > 0.98 * strip(need).area and below.intersection(strip(w / 2)).area > 0.98 * strip(w / 2).area:
                break
        else:
            continue
        break
    else:
        raise _no_room("a dovetail", "the tongue has to run right across a solid, straight-sided stretch of both pieces")
    outline = m3.CrossSection([[(-w / 2, 0), (w / 2, 0), (wide / 2, h), (-wide / 2, h)]])
    neck = m3.CrossSection([[(-w / 2, -0.5), (w / 2, -0.5), (w / 2, 0), (-w / 2, 0)]])

    def along(section, extra=0.0):  # section is drawn in x and z; run it along y
        return m3.Manifold.extrude(section, y1 - y0 + 2 * extra).rotate((90, 0, 0)).translate((x, y1 + extra, 0))

    tongue = along(outline + neck) ^ (j.a + j.b)
    slot = along(outline.offset(gap, m3.JoinType.Miter), 1)
    details = {"width_mm": w, "wide_end_mm": round(wide, 2), "height_mm": h, "slides_along": _r(j.axes[1]), "holds_against": "pulling apart and sliding across the tongue; glue or a tight fit stops it sliding out"}
    return None, tongue, slot, [], details


def _snap(j: Joint, gap: float, clip: dict, allowed: float, data: dict, material: str, repeated: bool, permanent: bool) -> tuple:
    back = SNAP["return_angle_deg"]["permanent" if permanent else "removable"]
    lead = SNAP["lead_angle_deg"]
    width = clip.get("width") or 6
    if clip.get("length") and clip.get("thickness") and clip.get("undercut"):
        require_safe(clip["length"], clip["thickness"], clip["undercut"], allowed, material)
    spots, strained = [], None
    for undercut in [clip["undercut"]] if clip.get("undercut") else (1.5, 1.2, 1.0):
        if undercut < gap + 0.5:
            raise UserError(f"An undercut of {undercut} mm holds too little with a clearance of {gap} mm. Use at least {gap + 0.5:.1f} mm.")
        for length in [clip["length"]] if clip.get("length") else (12, 15, 20, 25, 30):
            for thick in [clip["thickness"]] if clip.get("thickness") else (2.0, 1.6):
                try:
                    require_safe(length, thick, undercut, allowed, material)
                except UserError as error:
                    strained = error
                    continue
                nose = 1 + (undercut + 0.3) / np.tan(np.radians(lead))
                deep = length + nose + 0.5
                half_x, half_y = thick / 2 + undercut + gap + WALL, width / 2 + gap + WALL
                above, below = j.room("b", deep + WALL), j.room("a", 2)
                if above.is_empty or below.is_empty:
                    continue
                shapely.prepare(above)
                shapely.prepare(below)
                x0, y0, x1, y1 = j.shared.bounds
                good = [
                    (x, y)
                    for x in np.linspace(x0 + half_x, x1 - half_x, 31)
                    for y in np.linspace(y0 + half_y, y1 - half_y, 9)
                    if x1 - x0 > 2 * half_x and y1 - y0 >= 2 * half_y
                    and above.contains(box(x - half_x, y - half_y, x + half_x, y + half_y).buffer(-1e-6))
                    and below.contains(box(x - thick / 2, y - width / 2, x + thick / 2, y + width / 2).buffer(0.4))
                ]
                pairs = [(p, q) for p in good for q in good if q[0] - p[0] >= 2 * half_x and abs(p[1] - q[1]) < 1e-6]
                if pairs:
                    spots = max(pairs, key=lambda s: (round(s[1][0] - s[0][0], 3), -abs(s[0][1] - (y0 + y1) / 2)))
                    break
            if spots:
                break
        if spots:
            break
    if not spots:
        if strained and not any(clip.get(k) is None for k in ("length", "thickness", "undercut")):
            raise strained
        raise _no_room("two snap-fit arms", f"each needs about {2 * (2 / 2 + 1 + gap + WALL):.0f} x {width + 2 * (gap + WALL):.0f} mm of the face and 15 mm or more of solid depth in the second piece")
    ledge = undercut / np.tan(np.radians(back)) if back < 90 else 0.0
    t = thick / 2
    # Side view in x (bending direction) and z (along the arm), hook towards +x. The bearing edge is at z = length.
    arm = m3.CrossSection([[(-t, -0.5), (t, -0.5), (t, length - ledge), (t + undercut, length), (t + undercut, length + 1), (t - 0.3, length + nose), (-t, length + nose)]])
    foot = m3.CrossSection([[(-t - 0.4, 0), (-t - 0.4, -0.5), (t + 0.4, -0.5), (t + 0.4, 0), (t, 0.4), (-t, 0.4)]])
    channel = m3.CrossSection([[(-t - undercut - gap, -0.1), (t + gap, -0.1), (t + gap, deep), (-t - undercut - gap, deep)]])
    mouth = m3.CrossSection([[(-t - 0.4 - 2 * gap, -0.1), (t + 0.4 + 2 * gap, -0.1), (t + 0.4 + 2 * gap, 0), (t + gap, 0.4 + gap), (-t - gap, 0.4 + gap), (-t - 0.4 - 2 * gap, 0)]])
    # The recess follows the hook's back face, so the hook seats with `gap` to spare.
    recess = m3.CrossSection([[(t, length - ledge - gap), (t + undercut + gap, length - gap + gap * ledge / undercut), (t + undercut + gap, deep), (t, deep)]])

    def along(section, wide, spot, mirror):  # section is drawn in x and z; give it `wide` along y
        solid = m3.Manifold.extrude(section, wide).rotate((90, 0, 0)).translate((0, wide / 2, 0))
        return (solid.mirror((1, 0, 0)) if mirror else solid).translate((*spot, 0))

    arms, pockets = m3.Manifold(), m3.Manifold()
    for spot, mirror in zip(spots, (True, False)):
        arms += along(arm + foot, width, spot, mirror)
        pockets += along(channel + mouth + recess, width + 2 * gap, spot, mirror)
    numbers = snap_fit(length, thick, width, undercut, data["modulus_mpa"], data["friction"], lead)
    apart = snap_fit(length, thick, width, undercut, data["modulus_mpa"], data["friction"], back) if back < 90 else None
    details = {
        "clips": 2, "arm_length_mm": length, "arm_thickness_mm": thick, "arm_width_mm": width, "undercut_mm": undercut,
        "strain_percent": round(100 * numbers["strain"], 3), "allowed_strain_percent": round(100 * allowed, 3),
        "allowed_because": f"{material}, {'repeated use' if repeated else 'joined once'}. {data['why']}" + (f" {SNAP['repeated_use_why']}" if repeated else ""),
        "bend_force_n_per_clip": round(numbers["bend_force_n"], 2),
        "push_together_force_n": round(2 * numbers["push_force_n"], 1),
        "pull_apart_force_n": round(2 * apart["push_force_n"], 1) if apart and np.isfinite(apart["push_force_n"]) else "locked, not meant to open",
        "force_note": "calculated with a constant modulus, which overstates the force at larger strains",
    }  # fmt: skip
    return None, arms, pockets, [], details


def _screws(j: Joint, gap: float, size: str, insert: bool) -> tuple:
    s = SCREWS.get(size.upper() or "M3")
    if s is None:
        raise UserError(f"Screw size must be one of {', '.join(SCREWS)}")
    hole, wall = (s["insert_hole"], max(WALL, s["insert_wall"])) if insert else (s["tap"], WALL)
    depth = s["insert_length"] + 1 if insert else 2.5 * s["diameter"]
    room = j.room("a", depth + WALL).buffer(-hole / 2 - wall).intersection(j.room("b", 4).buffer(-s["head"] / 2 - gap - WALL))
    spots = _apart(room, 2 * s["head"], single=True)
    if not spots:
        raise _no_room(f"an {size or 'M3'} screw", f"it needs {hole + 2 * wall:.1f} mm of width and {depth + WALL:.1f} mm of depth in the first piece, and {s['head'] + 2 * (gap + WALL):.1f} mm of width in the second")
    cut_a, cut_b, grips = m3.Manifold(), m3.Manifold(), []
    for spot in spots:
        cut_a += _rod(hole, -depth, 0.1, spot)
        thick = (j.b ^ _rod(s["through"], 0, 1000, spot)).bounding_box()[5]
        cut_b += _rod(s["through"], -0.1, thick + 1, spot)
        grip = thick
        if thick > 4 + 1.5 * s["diameter"]:  # sink the head so a short screw reaches
            grip = max(4.0, 1.5 * s["diameter"])
            cut_b += _rod(s["head"] + 2 * gap, grip, thick + 1, spot)
        grips.append(grip + (s["insert_length"] if insert else 2 * s["diameter"]))
    details = {
        "screws": len(spots), "size": size.upper() or "M3", "hole_in_first_piece_mm": hole, "hole_depth_mm": depth, "through_hole_mm": s["through"],
        "head_bore_mm": round(s["head"] + 2 * gap, 2), "screw_length_mm_about": round(min(grips), 1), "why": LIMITS["screws"]["why"],
    }  # fmt: skip
    return cut_a, None, cut_b, [], details


def _magnets(j: Joint, gap: float, size: list[float]) -> tuple:
    d, h = size or LIMITS["magnet_mm"]["value"]
    depth = h + gap
    room = j.room("a", depth + WALL).intersection(j.room("b", depth + WALL)).buffer(-d / 2 - gap - WALL)
    spots = _apart(room, 2 * d, single=True)
    if not spots:
        raise _no_room("a magnet", f"it needs {d + 2 * (gap + WALL):.1f} mm of width and {depth + WALL:.1f} mm of depth in both pieces")
    cut = m3.Manifold()
    for spot in spots:
        cut += _rod(d + 2 * gap, -depth, depth, spot)
    return cut, None, cut, [], {"magnets": 2 * len(spots), "magnet_mm": [d, h], "pocket_mm": [round(d + 2 * gap, 2), round(depth, 2)], "note": "glue them in, and check which way they attract before the glue sets"}


# --- choosing and applying -----------------------------------------------------------


def recommend(permanent: bool, repeated: bool, load: str) -> tuple[str, str]:
    if permanent:
        return ("dovetail", "it holds a pull by shape, and glue locks it") if load == "pull_apart" else ("pins", "pins line the pieces up and the glued face carries the load")
    if load == "pull_apart":
        return "heat_set_insert", "screws in metal inserts hold a pull and survive being opened often"
    if load == "sideways":
        return "dovetail", "the tongue takes a sideways load by its shape"
    return ("magnet", "magnets open easily and never wear out when there is little load") if repeated else ("snap_fit", "it closes without tools and little load acts on it")


def connect(a: Model, b: Model, printer: dict, rules: Rules, kind: str, permanent: bool, repeated: bool, load: str, size: str, dimensions: dict) -> tuple[list[tuple[str, Model]], dict, np.ndarray]:
    """Two joined pieces in the places they have when assembled, plus loose parts laid out for printing."""
    why = "chosen by the user"
    if not kind:
        kind, why = recommend(permanent, repeated, load)
    measured = printer.get("clearance_mm")
    gap = measured or LIMITS["clearance_mm"]["value"]
    j = Joint(a, b)
    preset = a.materials.get(a.parts[0].slot, printer["filament"])
    material = facts(printer, preset)["type"]
    if kind == "pins":
        cut_a, add, cut_b, loose, details = _pins(j, gap, dimensions.get("diameter") or 0)
    elif kind == "dovetail":
        cut_a, add, cut_b, loose, details = _dovetail(j, gap, dimensions.get("width") or 0)
    elif kind == "snap_fit":
        allowed, data = allowable_strain(material, repeated)
        cut_a, add, cut_b, loose, details = _snap(j, gap, dimensions, allowed, data, material, repeated, permanent)
    elif kind in ("screw", "heat_set_insert"):
        cut_a, add, cut_b, loose, details = _screws(j, gap, size, kind == "heat_set_insert")
    else:
        disc = [dimensions["diameter"], dimensions["height"]] if dimensions.get("diameter") and dimensions.get("height") else []
        cut_a, add, cut_b, loose, details = _magnets(j, gap, disc)

    # A tongue or an arm belongs to the filament it grows from.
    host = max(range(len(a.parts)), key=lambda i: (to_solid(a.parts[i].mesh) ^ j.back(add)).volume()) if add is not None else 0

    def changed(model: Model, cut, extra) -> Model:
        parts = []
        for i, p in enumerate(model.parts):
            solid = to_solid(p.mesh)
            if cut is not None:
                solid -= j.back(cut)
            if extra is not None and i == host:
                solid += j.back(extra)
            parts.append(Part(p.name, to_mesh(solid), p.slot))
        return Model(parts, model.model_id, "add_connectors", model.materials, {}, dict(model.notes))

    new_a, new_b = changed(a, cut_a, add), changed(b, cut_b, None)
    for old, new in ((a, new_a), (b, new_b)):
        if len(geometry.union(new).decompose()) != len(geometry.union(old).decompose()):
            raise UserError(f"This joint would cut a piece apart. Use a smaller size or another joint than {kind}.")
    solids = [geometry.union(new_a), geometry.union(new_b), *(j.back(p) for p in loose)]
    clash = max((solids[i] ^ solids[k]).volume() for i in range(len(solids)) for k in range(i))
    if clash > 1e-2:
        raise UserError(f"The joined pieces would overlap by {clash:.2f} mm3 here. Use another joint or cut.")
    if kind == "snap_fit":
        new_a.notes["clip_axis"] = _r(j.axes[2], 6)
        details["print_orientation"] = _clip_orientation(new_a, rules)
    out = [(a.model_id, new_a), (b.model_id, new_b)]
    if loose:
        # Laid out for printing: each on its flat side, next to each other.
        flat = [p.translate((-p.bounding_box()[0], -p.bounding_box()[1], 0)).rotate((90, 0, 0)).translate((i * 2 * details["pin_diameter_mm"], 0, 0)) for i, p in enumerate(loose)]
        out.append(("pins", Model([Part(f"pin-{i}", to_mesh(p), a.parts[0].slot) for i, p in enumerate(flat, 1)], a.model_id, "add_connectors", {a.parts[0].slot: preset}, notes={"clip_axis": [0, 1, 0]})))
    report = {
        "joint": kind, "chosen_because": why, **details,
        "clearance_mm_per_side": gap,
        "clearance_from": "measured with make_fit_test on this printer" if measured else "default, not measured: suggest make_fit_test to the user before printing the real parts",
        "overlap_when_assembled_mm3": round(clash, 4),
        "needs_a_real_print_to_confirm": "fit, holding force and strength",
    }  # fmt: skip
    return out, report, j.axes[2]


def _clip_orientation(piece: Model, rules: Rules) -> str:
    """How to lay the piece so the arms bend along their layers; refuses when that costs too much support."""
    scored = [(quick_score(m, rules), lies_flat(m.notes["clip_axis"]), name) for m, name in ((turned(piece, d), n) for d, n in resting_faces(piece))]
    flat = min((s for s in scored if s[1]), default=None)
    best = min(scored)
    if flat is None or flat[0] - best[0] > LIMITS["clip_orientation_extra_mm3"]["value"]:
        raise UserError("The way this piece prints best stands the clip arms upright, so they would bend across the layers and snap off. Offer the user screws with heat-set inserts, pins or a dovetail instead.")
    return f"{flat[2]}: the arms then lie along the layers. optimize_print only tries such orientations for this piece."


# --- fit test ---------------------------------------------------------------------------


def fit_test(diameter: float = 8) -> tuple[Model, list[float]]:
    """A strip with one hole per clearance, marked by notches, and one pin to try in them."""
    gaps = LIMITS["fit_test_clearances_mm"]["value"]
    pitch, height = diameter + 6, 6
    strip = m3.Manifold.cube((pitch * len(gaps), pitch + 5, height))
    for i, gap in enumerate(gaps):
        x = pitch * (i + 0.5)
        strip -= _rod(diameter + 2 * gap, -1, height + 1, (x, pitch / 2 + 5))
        for k in range(i + 1):  # hole number = count of notches in front of it
            strip -= m3.Manifold.cube((0.8, 3, 2)).translate((x - (i + 1) * 0.75 + k * 1.5 + 0.35, -1, height - 1))
    knob = m3.Manifold.cube((diameter + 6, diameter + 6, 4), True).translate((0, 0, 2))
    pin = knob + _rod(diameter, 3, 14) + m3.Manifold.cylinder(1, diameter / 2, diameter / 2 - 0.7, 64).translate((0, 0, 14))
    parts = [Part("strip", to_mesh(strip)), Part("pin", to_mesh(pin.translate((diameter, -diameter - 4, 0))))]
    return Model(parts, None, "make_fit_test"), gaps
