"""Slice alternatives and keep the one that uses the least filament."""

import os
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass

import numpy as np

from . import check, geometry, store
from .check import LIMITS, Finding, Rules, Setup
from .load import place
from .orca import OrcaError
from .printer import current, profiles, rules
from .slicing import Sliced, slice_model
from .store import Model, Part, UserError

USES = LIMITS["intended_use"]
KEEP_ORIENTATIONS = 5
SLICER = ("supports", "brim", "orientation")  # findings that a setup, not a new shape, must remove


@dataclass
class Candidate:
    model: Model
    facing: str
    setup: Setup
    settings: dict[str, str]
    findings: list[Finding]
    because: list[str]
    result: Sliced | None = None
    problem: str = ""

    def label(self) -> dict:
        s = self.settings
        return {
            "orientation": self.facing,
            "supports": s["support_type"] + f", below {s['support_threshold_angle']} deg from the bed" if self.setup.supports else "none",
            "brim_mm": self.setup.brim,
            "walls": int(s["wall_loops"]),
            "infill": s["sparse_infill_density"],
        }


def turned(model: Model, down: np.ndarray) -> Model:
    """The model rotated so that direction `down` points at the bed. Not stored yet."""
    down = np.asarray(down, float) / np.linalg.norm(down)
    axis, cos = np.cross(down, (0, 0, -1.0)), -down[2]
    if np.linalg.norm(axis) < 1e-9:
        rotation = np.eye(3) if cos > 0 else np.diag([1.0, -1.0, -1.0])
    else:
        k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
        rotation = np.eye(3) + k + k @ k / (1 + cos)
    matrix = np.eye(4)
    matrix[:3, :3] = rotation
    parts = [Part(p.name, p.mesh.copy(), p.slot) for p in model.parts]
    for p in parts:
        p.mesh.apply_transform(matrix)
    place(parts)
    notes = dict(model.notes)
    if "clip_axis" in notes:
        notes["clip_axis"] = (rotation @ notes["clip_axis"]).round(6).tolist()
    return Model(parts, model.model_id, "optimize_print", model.materials, {}, notes)


def resting_faces(model: Model) -> list[tuple[np.ndarray, str]]:
    """Directions the part can stand on: the present one, then faces of its convex hull."""
    mesh = model.merged()
    hull, com = mesh.convex_hull, geometry.centre_of_mass(mesh)
    groups: list[list] = []
    for normal, area, centre in zip(hull.face_normals, hull.area_faces, hull.triangles_center):
        for g in groups:
            if g[0] @ normal > 0.9998:
                g[1] += area
                break
        else:
            groups.append([normal, area, centre])
    out = [(np.array([0, 0, -1.0]), "as loaded")]
    for normal, _, centre in sorted(groups, key=lambda g: -g[1])[:24]:
        if normal[2] > -0.9998 and (centre - com) @ normal > 0:
            axis = int(np.abs(normal).argmax())
            name = f"{'-+'[int(normal[axis] > 0)]}{'xyz'[axis]} side down" if abs(normal[axis]) > 0.9998 else f"face with normal {np.round(normal, 2).tolist()} down"
            out.append((normal, name))
    return out


def lies_flat(axis) -> bool:
    """Whether a direction is close enough to horizontal for a clip arm to bend along its layers."""
    return abs(axis[2]) < 0.3


def quick_score(model: Model, limits: Rules) -> float:
    """Rough extra material of an orientation, in mm3: support under overhangs plus a penalty for a poor stand."""
    mesh = model.merged()
    down, height = -mesh.face_normals[:, 2], mesh.triangles_center[:, 2]
    steep = (down > np.sin(np.radians(limits.overhang_deg))) & (height > limits.layer_height)
    support = 0.15 * float((mesh.area_faces * down * height)[steep].sum())
    contact = float(mesh.area_faces[(down > 0.999) & (height < limits.layer_height)].sum())
    base = max(contact, 1.0)
    tip = max(0.0, float(mesh.extents[2]) / np.sqrt(base) - LIMITS["height_to_base_ratio"]["value"]) * 100
    return support + tip + (500 if contact < LIMITS["bed_contact_mm2"]["value"] else 0)


def _setups(model: Model, facing: str, limits: Rules, use: dict, process: dict) -> list[Candidate]:
    """Slicer settings worth trying for one orientation, each already past the printability limits."""
    brim, why = 0, []
    for brim in LIMITS["brim_widths_mm"]["value"]:
        left = check.check(model, limits, Setup(True, brim), layers=False)
        if not any(f.fix in ("brim", "orientation") for f in left):
            break
    else:  # no brim holds it, so spare it the slow check of every layer
        settings = {"support_type": "none", "support_threshold_angle": "0", "wall_loops": str(use["walls"]), "sparse_infill_density": f"{use['infill_percent']}%"}
        return [Candidate(model, facing, Setup(False, brim), settings, left, why)]
    bare = check.check(model, limits)
    needs = [f for f in bare if f.fix == "supports"]
    if brim:
        why.append(f"{brim} mm brim: " + "; ".join(f"{f.code} ({f.measured:.3g}, limit {f.limit:g} {f.unit})" for f in bare if f.fix in ("brim", "orientation")))
    if needs:
        why.append("supports: " + "; ".join(f"{f.code} at {f.location} ({f.measured:.3g}, limit {f.limit:g} {f.unit})" for f in needs[:4]))
    remaining = check.check(model, limits, Setup(bool(needs), brim), layers=False)
    least, usual = str(round(90 - limits.overhang_deg)), process.get("support_threshold_angle", "30")
    supports = [{"enable_support": "0", "support_type": process.get("support_type", "normal(auto)"), "support_threshold_angle": usual}]
    if needs:
        angles = {least, usual} if float(usual) > float(least) else {least}
        supports = [{"enable_support": "1", "support_type": kind, "support_threshold_angle": a} for kind in ("tree(auto)", "normal(auto)") for a in sorted(angles)]
    walls, infill = use["walls"], use["infill_percent"]
    default = (max(int(float(process.get("wall_loops", walls))), walls), max(float(process.get("sparse_infill_density", f"{infill}%").rstrip("%")), infill))
    out = []
    for support in supports:
        for w, i in dict.fromkeys([(walls, infill), default]):
            settings = support | {
                "brim_type": "outer_only" if brim else "no_brim",
                "brim_width": str(brim),
                "wall_loops": str(w),
                "sparse_infill_density": f"{i:g}%",
            }
            out.append(Candidate(model, facing, Setup(bool(needs), brim), settings, remaining, why))
    return out


def optimize(model: Model, intended_use: str, budget: float, progress: Callable[[float, float, str], None] = lambda *_: None) -> dict:
    """Lowest-filament setup among those tried; orientation, supports, brim, walls and infill."""
    deadline = time.monotonic() + budget
    printer = current()
    limits, stated = rules(printer), bool(intended_use)
    intended_use = intended_use or "functional"
    use = USES[intended_use]
    if any(not geometry.is_solid(p.mesh) for p in model.parts):
        raise UserError("The mesh is not a closed solid. Run repair_model first.")
    process = profiles().resolve(printer["vendor"], "process", printer["process"])
    progress(0, 1, "scoring orientations")
    options = [(turned(model, down), name) for down, name in resting_faces(model)]
    fits = [(m, n) for m, n in options if m.merged().extents[2] <= limits.height and check.bed_angle(m.merged(), limits) is not None]
    if not fits:
        raise UserError("The model does not fit this printer in any stable orientation. split_model can cut it, if the user wants that.")
    if "clip_axis" in model.notes:  # snap-fit arms and pins must lie along the layers, or they break between them
        fits = [o for o in fits if lies_flat(o[0].notes["clip_axis"])]
        if not fits:
            raise UserError("No orientation that fits the printer lays the snap-fit arms or pins along the layers. Use another joint.")
    ranked = sorted(fits, key=lambda o: quick_score(o[0], limits))
    chosen = ranked[:KEEP_ORIENTATIONS]
    if fits[0][1] == "as loaded" and all(n != "as loaded" for _, n in chosen):
        chosen.append(fits[0])
    workers = max(1, min(8, (os.cpu_count() or 2) // 3))  # each slicer process runs several threads itself
    with ThreadPoolExecutor(workers) as pool:
        candidates = [c for group in pool.map(lambda o: _setups(*o, limits, use, process), chosen) for c in group]
        # A shape problem such as a thin wall cannot be sliced away, but some orientations may avoid it.
        blockers = {id(c): sum(f.fix in SLICER for f in c.findings) for c in candidates}
        fewest = min((len(c.findings) for c in candidates if not blockers[id(c)]), default=None)
        rejected = [{**c.label(), "rejected_for": sorted({f.code for f in c.findings})} for c in candidates if blockers[id(c)]]
        candidates = [c for c in candidates if not blockers[id(c)]]
        original = turned(model, np.array([0, 0, -1.0]))
        jobs = {}

        def cut(which: Model, settings: dict) -> Sliced:
            left = deadline - time.monotonic()
            if left <= 0:
                raise OrcaError("the time budget ran out")
            return slice_model(which, printer, settings, left)

        if fits[0][1] == "as loaded":
            jobs[pool.submit(cut, original, {})] = "default"
            if any(f.fix == "supports" for f in check.check(original, limits)):
                jobs[pool.submit(cut, original, {"enable_support": "1"})] = "default with supports"
        for c in candidates:
            jobs[pool.submit(cut, c.model, c.settings)] = c
        total, base, pending = len(jobs), {}, set(jobs)
        while pending and (left := deadline - time.monotonic()) > 0:
            finished, pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED)
            for job in finished:
                target = jobs[job]
                try:
                    result = job.result()
                except OrcaError as error:
                    if isinstance(target, Candidate):
                        target.problem = str(error)
                    continue
                if isinstance(target, Candidate):
                    if target.setup.supports and result.support == 0:
                        target.problem = "the slicer generated no supports although the check requires them"
                    elif target.setup.brim and not result.has_brim:  # supports can take its place around small feet
                        target.problem = "the slicer generated no brim although the check requires it"
                    else:
                        target.result = result
                else:
                    base[target] = result
            progress(total - len(pending), total, "slicing candidates")
        for job in pending:
            job.cancel()
    tried = sorted((c for c in candidates if c.result), key=lambda c: (round(c.result.grams, 2), c.result.seconds))
    rejected += [{**c.label(), "rejected_for": [c.problem]} for c in candidates if c.problem]
    # Setups that keep a shape problem another orientation avoids never win, but the user should know what that costs.
    flawed = [c for c in tried if len(c.findings) != fewest]
    tried = [c for c in tried if len(c.findings) == fewest]
    if not tried:
        if any(not c.result and not c.problem for c in candidates) or time.monotonic() >= deadline:
            raise UserError(f"The time budget of {budget:g} s ran out before a usable setup was sliced. Call again with a larger time_budget_s.")
        reasons = "; ".join(sorted({r for c in rejected for r in c["rejected_for"]}))
        raise UserError(f"No setup met the limits: {reasons}")

    def report(c: Candidate) -> dict:
        saved = store.save(Model(c.model.parts, model.model_id, "optimize_print", model.materials, c.settings, c.model.notes), model.model_id)
        return {"model_id": saved.model_id, **c.label(), **c.result.as_dict()}

    best = tried[0]
    out = {
        "result": f"lowest of {len(tried)} candidates tried",
        "intended_use": intended_use if stated else "functional (assumed, the user did not say)",
        "minimums": {k: v for k, v in use.items()},
        "winner": report(best),
        "runner_up": report(tried[1]) if len(tried) > 1 else None,
        "extra_material_needed_because": best.because or ["nothing: no supports and no brim"],
        "still_failing": [f.as_dict() for f in best.findings],
        "profile": f"{printer['machine']} / {printer['process']}",
        "slicer": best.result.slicer,
        "rejected": rejected[:12],
        "not_finished_in_time": sum(1 for c in candidates if not c.result and not c.problem),
        "needs_a_real_print_to_confirm": "that the part holds to the bed, supports come off cleanly and it is strong enough",
    }
    if flawed and flawed[0].result.grams < best.result.grams:
        out["lighter_but_fails_a_limit"] = {**report(flawed[0]), "fails": [f.as_dict() for f in flawed[0].findings], "note": "worth using if the user corrects the shape or accepts this"}
    if "default" in base:
        plain_check = {f.code for f in check.check(original, limits) if f.fix in SLICER}
        out["default_profile_as_loaded"] = {**base["default"].as_dict(), "fails": sorted(plain_check)}
        fair = base.get("default with supports", base["default"])
        out["saving_vs_default"] = {
            "compared_with": "default profile as loaded" + (", with the supports it needs" if fair is not base["default"] else ""),
            "grams": round(fair.grams - best.result.grams, 2),
            "percent": round(100 * (1 - best.result.grams / fair.grams), 1),
            "grams_vs_unsupported_default": round(base["default"].grams - best.result.grams, 2),
            "time_s": round(fair.seconds - best.result.seconds),
        }
    else:
        out["saving_vs_default"] = "unknown: the default setup does not fit the printer or did not finish in time"
    return out
