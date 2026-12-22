"""STEP files, small edits and plates."""

import json
import re
import zipfile
from pathlib import Path

import manifold3d as m3
import numpy as np
import pytest
import shapes

from print_prep import edit, geometry, materials, plate, printer, slicing, store
from print_prep.check import Rules
from print_prep.load import load
from print_prep.orca import OrcaError
from print_prep.store import UserError

DATA = Path(__file__).parent / "data"
RULES = Rules()


def change(model, action, region="", value=0.0):
    new, report = edit.edit(model, action, region, value, RULES)
    return store.save(new, "edited"), report


def named(model, kind, **near):
    """The region of a kind whose info matches."""
    return next(r for r in geometry.regions(model) if r.kind == kind and all(np.allclose(r.info[k], v, atol=0.02) for k, v in near.items()))


# --- STEP


def test_step_keeps_unit_holes_and_names(tmp_path):
    model, info = load(str(DATA / "plate.step"), "", RULES)
    assert info["size_mm"] == pytest.approx([40, 30, 6], abs=1e-3) and info["unit_used"] == "stated in the file"
    assert sorted(r.info["diameter"] for r in geometry.regions(model) if r.kind == "hole") == pytest.approx([5, 8], abs=0.02)
    assert model.merged().volume == pytest.approx(7200 - np.pi * (2.5**2 + 4**2) * 6, rel=1e-3)
    centimetres = tmp_path / "cm.STEP"
    centimetres.write_text((DATA / "plate.step").read_text().replace(".MILLI.", ".CENTI."))
    assert load(str(centimetres), "", RULES)[1]["size_mm"] == pytest.approx([400, 300, 60], abs=1e-2)
    pair, info = load(str(DATA / "pair.step"), "", RULES)
    assert sorted(info["parts"]) == ["low", "tall"] and all(geometry.is_solid(p.mesh) for p in pair.parts)


def test_broken_step_is_an_error(tmp_path):
    bad = tmp_path / "bad.step"
    for text in ("not a step file", (DATA / "plate.step").read_text()[:9000]):
        bad.write_text(text)
        with pytest.raises(UserError):
            load(str(bad), "", RULES)


# --- edits


def test_thicken_fixes_the_fin_of_the_example(a1):
    model, _ = load(str(Path(__file__).parents[1] / "examples" / "bracket.stl"), "", printer.rules(a1))
    fin = named(model, "flat", area=18 * 12, normal=(1, 0, 0))
    new, report = edit.edit(model, "thicken", fin.id, 0.84, printer.rules(a1))
    assert [f["code"] for f in report["shape_findings"]["before"]] == ["thin_wall"] and not report["shape_findings"]["after"]
    assert new.merged().volume - model.merged().volume == pytest.approx(0.54 * 18 * 12, rel=1e-3)
    assert new.merged().extents == pytest.approx(model.merged().extents) and report["bodies"] == {"before": 1, "after": 1}


def test_thicken_refuses_what_is_not_an_even_wall(stored):
    step = stored(shapes.to_mesh(shapes.block(20, 20, 4) + shapes.block(10, 20, 4, (5, 0, -4))))
    with pytest.raises(UserError, match="not one even wall"):
        change(step, "thicken", named(step, "flat", normal=(0, 0, 1)).id, 12)
    plate_ = stored(shapes.plate_with_holes())
    with pytest.raises(UserError, match="already 6.00 mm"):
        change(plate_, "thicken", named(plate_, "flat", normal=(0, 0, 1)).id, 3)
    with pytest.raises(UserError, match="not a flat face"):
        change(plate_, "thicken", "hole-1", 9)


def test_thicken_leaves_holes_open(stored):
    old = stored(shapes.plate_with_holes())
    new, _ = change(old, "thicken", named(old, "flat", normal=(0, 0, 1)).id, 8)
    assert new.merged().extents[2] == pytest.approx(8) and new.merged().volume == pytest.approx(old.merged().volume * 8 / 6, rel=1e-4)


def test_remove_a_foot_and_fill_a_hole(stored):
    old = stored(shapes.footed_plate())
    new, _ = change(old, "remove", "protrusion-1")
    assert old.merged().volume - new.merged().volume == pytest.approx(8 * 8 * 4, abs=0.1)
    assert sum(r.kind == "protrusion" for r in geometry.regions(new)) == 3
    holes = stored(shapes.plate_with_holes())
    filled, _ = change(holes, "remove", named(holes, "hole", diameter=5).id)
    assert [r.info["diameter"] for r in geometry.regions(filled) if r.kind == "hole"] == pytest.approx([8], abs=0.02)


@pytest.mark.parametrize("size", [3.2, 6.4])
def test_resize_hole_both_ways(stored, size):
    old = stored(shapes.plate_with_holes())
    new, report = change(old, "resize_hole", named(old, "hole", diameter=5).id, size)
    hole = named(new, "hole", centre=(-10, 0, 3))
    assert hole.info["diameter"] == pytest.approx(size, abs=0.03) and hole.info["depth"] == pytest.approx(6, abs=1e-3)
    assert "warning" not in report and new.merged().extents == pytest.approx(old.merged().extents)


def test_blind_hole_keeps_its_depth_and_wide_hole_warns(stored):
    old = stored(shapes.to_mesh(shapes.block(20, 20, 10) - m3.Manifold.cylinder(6, 2, 2, 64).translate((0, 0, 4))))
    new, _ = change(old, "resize_hole", "hole-1", 6)
    assert named(new, "hole").info["depth"] == pytest.approx(6, abs=0.01)
    assert "breaks through" in change(old, "resize_hole", "hole-1", 24)[1]["warning"]


def test_hole_in_a_curved_surface_is_refused(stored):
    tube = m3.Manifold.cylinder(20, 10, 10, 96) - m3.Manifold.cylinder(20, 2, 2, 48, True).rotate((90, 0, 0)).translate((0, 0, 10))
    model = stored(shapes.to_mesh(tube))
    with pytest.raises(UserError, match="slanted or curved"):
        change(model, "resize_hole", "hole-1", 6)


def test_edit_stays_inside_its_own_part(stored, a1):
    """Thickening one material must not overlap the other."""
    two, _ = materials.assign(stored(shapes.cube()), a1, [{"box": [[-20, -20, 10], [20, 20, 30]], "material": "TPU"}], "PLA")
    top = [r for r in geometry.regions(two) if r.kind == "flat" and np.allclose(r.info["normal"], (0, 0, 1))]
    new, _ = change(two, "thicken", next(r for r in top if r.info["centre"][2] > 15).id, 12)
    a, b = (geometry.to_solid(p.mesh) for p in new.parts)
    assert (a ^ b).volume() < 1e-6 and [p.slot for p in new.parts] == [p.slot for p in two.parts]


def test_scale(stored):
    new, report = change(stored(shapes.plate_with_holes()), "scale", value=1.5)
    assert new.merged().extents == pytest.approx([60, 45, 9]) and "screws" in report["note"]
    for bad in (0, -1, 1000):
        with pytest.raises(UserError, match="scale factor"):
            change(new, "scale", value=bad)


# --- plates


def with_settings(model, **settings):
    return store.save(store.Model(model.parts, materials=model.materials, settings=settings), "set")


def test_plate_adds_up_and_keeps_each_setup(stored, a1):
    tee = with_settings(stored(shapes.t_shape()), enable_support="1", support_type="tree(auto)", brim_type="outer_only", brim_width="5", wall_loops="4")
    cube = stored(shapes.cube())
    alone = [slicing.slice_model(m, a1, m.settings) for m in (tee, cube)]
    got = slicing.slice_model(plate.combine([tee, cube, cube], a1["filament"]), a1)
    assert got.grams - got.start_purge == pytest.approx(sum(s.grams - s.start_purge for s in (*alone, alone[1])), rel=0.01)
    assert got.support == pytest.approx(alone[0].support, rel=0.05) and got.has_brim
    text = zipfile.ZipFile(got.project).read("3D/3dmodel.model").decode()
    assert len(re.findall("<item ", text)) == 3


def test_plate_that_is_too_full_is_refused(stored, a1):
    slab = stored(shapes.to_mesh(shapes.block(150, 150, 1)))
    with pytest.raises(OrcaError, match="do not fit on one plate"):
        slicing.slice_model(plate.combine([slab, slab, slab], a1["filament"]), a1)


def test_plate_shares_slots_by_filament(stored, a1):
    halves = [{"box": [[-20, -20, 10], [20, 20, 30]], "material": "TPU"}]
    mixed, _ = materials.assign(stored(shapes.cube()), a1, halves, "PLA")
    soft, _ = materials.assign(stored(shapes.cube()), a1, [{"box": [[-20, -20, -1], [20, 20, 30]], "material": "TPU", "slot": 1}], "TPU")
    two_colours, _ = materials.assign(stored(shapes.cube()), a1, [halves[0] | {"material": "PLA", "slot": 2}], "PLA")
    got = plate.combine([mixed, soft], a1["filament"])
    assert [p.slot for p in got.parts] == [1, 2, 2] and "TPU" in got.materials[2]
    got = plate.combine([mixed, two_colours], a1["filament"])
    slots = [p.slot for p in got.parts]
    assert slots[2] == 1 and slots[3] == 3 and "PLA" in got.materials[3]
    json.dumps(got.notes)
