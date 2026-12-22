"""Smoothing, splitting, connectors and the fit test: the geometry itself."""

import numpy as np
import pytest
import shapes

from print_prep import connect, geometry, printer, smooth, split, store
from print_prep.optimize import optimize
from print_prep.store import UserError


@pytest.fixture
def halves(stored, a1):
    """An 80x30x60 bar cut at x = 0; the first piece is on the left."""

    def cut(solid=None, normal=(1, 0, 0), at=0.0):
        model = stored(shapes.to_mesh(solid or shapes.block(80, 30, 60)))
        pieces = [store.save(p, "piece") for p in split.by_plane(model, normal, at)]
        return sorted(pieces, key=lambda p: float(p.merged().center_mass @ np.array(normal)))

    return cut


def join(pieces, printer_, kind="", permanent=False, repeated=False, load="little", size="", **dims):
    models, report, axis = connect.connect(*pieces, printer_, printer.rules(printer_), kind, permanent, repeated, load, size, dims)
    return [geometry.union(m) for _, m in models], report, axis, models


# --- smoothing


def test_smoothing_keeps_volume_flats_and_holes(stored):
    old = stored(shapes.rough_ball())
    new, report = smooth.smooth(old, [], "medium", True)

    def roughness(m):
        mesh = m.merged()
        skin = mesh.vertices[(np.linalg.norm(mesh.vertices[:, :2], axis=1) > 6) & (mesh.vertices[:, 2] > -10)]
        return np.std(np.linalg.norm(skin, axis=1))

    assert roughness(new) < 0.5 * roughness(old)
    assert abs(report["volume_change_percent"]) < 0.05 and 0 < report["max_deviation_mm"] < 0.8
    base = [m.merged().bounds[0, 2] for m in (old, new)]
    assert base[0] == pytest.approx(base[1], abs=1e-3)
    holes = [[r for r in geometry.regions(store.save(m, "x") if not m.model_id else m) if r.kind == "hole"] for m in (old, new)]
    assert holes[1][0].info["diameter"] == pytest.approx(holes[0][0].info["diameter"], abs=0.01)


def test_smoothing_a_cube_needs_permission_to_round_it(stored):
    cube = stored(shapes.cube())
    with pytest.raises(UserError, match="stays sharp"):
        smooth.smooth(cube, [], "medium", True)
    new, report = smooth.smooth(cube, [], "strong", False)
    assert report["max_deviation_mm"] > 0.1 and new.merged().volume == pytest.approx(8000, rel=1e-3)


# --- splitting


def test_plane_and_region_cuts_add_up(stored):
    t = stored(shapes.t_shape())
    for pieces in (split.by_plane(t, (0, 0, 1), 30), split.by_plane(t, (1, 1, 0), 3), split.by_region(t, "protrusion-1")):
        assert len(pieces) >= 2 and all(geometry.is_solid(p.merged()) for p in pieces)
        assert sum(p.merged().volume for p in pieces) == pytest.approx(t.merged().volume, rel=1e-6)
    with pytest.raises(UserError, match="does not cut"):
        split.by_plane(t, (0, 0, 1), 99)


def test_split_to_fit_avoids_thin_and_detailed_places(stored, a1):
    bar = stored(shapes.long_bar_with_thin_middle())
    limits = printer.rules(a1)
    pieces, cuts = split.to_fit(bar, limits)
    report = split.report(bar, pieces, cuts, limits)
    assert all(p["fits_printer"] and p["lay_on_bed"] for p in report["pieces"]) and abs(report["volume_change_mm3"]) < 0.1
    for cut in cuts:
        assert not -30 < cut["at"] < 30 and not 54 < cut["at"] < 66 and not cut["crosses_thin_walls"]
    with pytest.raises(UserError, match="already fits"):
        split.to_fit(stored(shapes.cube()), limits)


def test_split_for_supports_cuts_the_spool_at_a_disc(stored, a1):
    limits = printer.rules(a1)
    pieces, cuts, numbers = split.for_supports(stored(shapes.spool()), limits)
    assert len(pieces) == 2 and cuts[0]["at"] in (4, 34)
    assert numbers["support_estimate_after_mm3"] < 0.3 * numbers["support_estimate_before_mm3"]
    with pytest.raises(UserError, match="No single cut"):
        split.for_supports(stored(shapes.t_shape()), limits)  # lies flat without supports


def test_split_keeps_materials(stored, a1):
    from print_prep import materials

    two, _ = materials.assign(stored(shapes.cube()), a1, [{"box": [[-20, -20, 10], [20, 20, 30]], "material": "TPU"}], "PLA")
    left, right = split.by_plane(two, (1, 0, 0), 0)
    assert [sorted(p.slot for p in m.parts) for m in (left, right)] == [[1, 2], [1, 2]]


# --- connectors


def test_snap_fit_numbers_from_the_brief():
    got = connect.snap_fit(20, 2, 6, 1.5, 2000)
    assert got["strain"] == pytest.approx(0.01125) and got["bend_force_n"] == pytest.approx(4.5)
    flat = connect.snap_fit(20, 2, 6, 1.5, 2000, friction=0.3, angle=30)
    slope = np.tan(np.radians(30))
    assert flat["push_force_n"] == pytest.approx(4.5 * (0.3 + slope) / (1 - 0.3 * slope))


def test_overstrained_clip_is_refused_with_a_fix(halves, a1):
    with pytest.raises(UserError, match="would break") as error:
        join(halves(), a1, "snap_fit", length=10, thickness=3, undercut=2)
    text = str(error.value)
    length = float(text.split("length to at least ")[1].split(" ")[0])
    assert connect.snap_fit(length, 3, 6, 2, 2750)["strain"] <= 0.019
    with pytest.raises(UserError, match="no sourced strain limit for TPU"):
        connect.allowable_strain("TPU", False)


def test_repeated_use_lowers_the_limit():
    assert connect.allowable_strain("PLA", True)[0] == pytest.approx(0.6 * connect.allowable_strain("PLA", False)[0])


@pytest.mark.parametrize("kind", connect.KINDS)
@pytest.mark.parametrize("normal", [(1, 0, 0), (0, 0, 1), (1, 0, 1)])
def test_every_joint_fits_together_without_overlap(halves, a1, kind, normal):
    pieces = halves(normal=normal, at=0 if normal[2] == 0 else 30)
    before = [geometry.union(p).volume() for p in pieces]
    solids, report, axis, models = join(pieces, a1, kind)
    assert report["overlap_when_assembled_mm3"] < 1e-2 and "default" in report["clearance_from"]
    assert all(geometry.is_solid(p.mesh) for _, m in models for p in m.parts)
    assert solids[1].volume() < before[1]
    if kind in ("dovetail", "snap_fit"):
        assert solids[0].volume() > before[0]
        moved = solids[1].translate((2 * axis).tolist())
        assert (moved ^ solids[0]).volume() > 1  # pulled 2 mm apart, the shapes catch
    else:
        moved = solids[1].translate((2 * axis).tolist())
        assert (moved ^ solids[0]).volume() < 1e-2


def test_clip_has_room_to_bend(halves, a1):
    (left, right), report, axis, _ = join(halves(), a1, "snap_fit")
    # Bent inwards by the undercut, a clip must clear the pocket on its whole way in.
    arms = left.trim_by_plane((1, 0, 0), 0.5)  # both arms, without the chamfered foot
    upper = arms.trim_by_plane((0, 0, 1), 30)
    bent = upper.translate((0, 0, -report["undercut_mm"]))
    for back in np.linspace(0.6, report["arm_length_mm"], 8):
        assert (bent.translate((-float(back), 0, 0)) ^ right).volume() < 1e-2
    assert (upper.translate((-2, 0, 0)) ^ right).volume() > 0.5


def test_measured_clearance_is_used(halves, a1):
    _, report, *_ = join(halves(), a1 | {"clearance_mm": 0.35}, "pins", diameter=6)
    assert report["hole_diameter_mm"] == 6.7 and "measured" in report["clearance_from"]


def test_joint_follows_the_need(halves, a1):
    pieces = halves()
    assert join(pieces, a1, load="pull_apart")[1]["joint"] == "heat_set_insert"
    assert join(pieces, a1, load="sideways")[1]["joint"] == "dovetail"
    assert join(pieces, a1, permanent=True)[1]["joint"] == "pins"
    assert join(pieces, a1)[1]["joint"] == "snap_fit"


def test_no_room_is_explained(halves, a1):
    small = halves(shapes.block(20, 6, 6), at=0)
    for kind in connect.KINDS:
        with pytest.raises(UserError, match="too small|cut a piece"):
            join(small, a1, kind)
    with pytest.raises(UserError, match="do not share"):
        a, b = halves()
        join((a, a), a1, "pins")


def test_upright_clips_are_refused(halves, a1):
    # A wide mushroom prints best on its cap, which would stand arms on the stem upright.
    cap = shapes.block(150, 150, 6) + shapes.block(60, 30, 70, (0, 0, 6))
    foot, top = halves(cap, (0, 0, 1), 40)
    with pytest.raises(UserError, match="Offer the user"):
        join((foot, top), a1, "snap_fit")


def test_clips_are_printed_along_their_layers(halves, a1):
    _, _, _, models = join(halves(), a1, "snap_fit")
    piece = store.save(models[0][1], "clip")
    best = store.get(optimize(piece, "", 60)["winner"]["model_id"])
    assert abs(best.notes["clip_axis"][2]) < 0.3
    arm = best.merged().vertices  # the stored axis really is the arms' direction in the turned model
    along = arm @ np.array(best.notes["clip_axis"])
    assert np.ptp(along) == pytest.approx(np.ptp(piece.merged().vertices[:, 0]), abs=0.01)


def test_pins_are_printed_lying_down(halves, a1):
    _, _, _, models = join(halves(), a1, "pins", diameter=3)
    pins = store.save(models[2][1], "pins")
    got = optimize(pins, "", 60)
    for setup in filter(None, (got["winner"], got["runner_up"])):
        assert store.get(setup["model_id"]).merged().extents[2] <= 3


# --- fit test


def test_fit_test_holes_measure_right():
    model, gaps = connect.fit_test()
    strip = store.save(store.Model([model.parts[0]]), "strip")
    holes = sorted((r for r in geometry.regions(strip) if r.kind == "hole"), key=lambda r: r.info["centre"][0])
    assert [round(h.info["diameter"], 3) for h in holes] == [round(8 + 2 * g, 3) for g in gaps]
    assert all(geometry.is_solid(p.mesh) for p in model.parts)
