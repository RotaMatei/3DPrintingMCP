"""Slices with the real OrcaSlicer."""

import json
import subprocess
import zipfile
from pathlib import Path

import numpy as np
import pytest
import shapes
import trimesh

from print_prep import optimize as optimizer
from print_prep import slicing, store
from print_prep.check import Rules, Setup, check
from print_prep.load import read
from print_prep.optimize import optimize
from print_prep.orca import OrcaError, find_orca
from print_prep.printer import choose, rules
from print_prep.store import UserError


def test_grams_match_the_solid_volume_at_full_infill(stored, a1):
    got = slicing.slice_model(stored(shapes.cube()), a1, {"sparse_infill_density": "100%"}).as_dict()
    assert got["model_g"] == pytest.approx(8 * 1.26, rel=0.03)  # 8 cm3 of PLA at 1.26 g/cm3
    parts = got["model_g"] + got["supports_g"] + got["brim_g"] + got["filament_change_waste_g"] + got["start_purge_g"]
    assert parts == pytest.approx(got["total_g"], abs=0.03)


def test_changing_the_printer_changes_profile_and_estimate(stored):
    model = stored(shapes.cube())
    first = choose("BBL", "Bambu Lab A1", "0.4", 4)
    a = slicing.slice_model(model, first)
    second = choose("Creality", "Creality Ender-3 V3 SE", "0.4", 1)
    b = slicing.slice_model(model, second)
    assert first["machine"] != second["machine"] and a.seconds != b.seconds and a.grams != b.grams


def test_supports_and_brim_are_counted_apart(stored, a1):
    got = slicing.slice_model(stored(shapes.t_shape()), a1, {"enable_support": "1", "brim_type": "outer_only", "brim_width": "5"})
    assert got.support > 0.5 and got.brim > 0.01
    assert got.filaments[0]["brim_g"] == pytest.approx(got.brim, abs=0.01)


def test_a_brim_the_slicer_skips_does_not_count(stored, a1):
    """Supports around the feet of this L leave no room for the brim that should stop it tipping over."""
    feet = shapes.block(8, 8, 4, (5.5, -15.5, 0)) + shapes.block(8, 8, 4, (5.5, 15.5, 0))
    model = stored(shapes.to_mesh(feet + shapes.block(25, 45, 5, (0, 0, 4)) + shapes.block(25, 5, 40, (0, 20, 9))))
    got = optimize(model, "", 120)
    assert any("no brim" in reason for r in got["rejected"] for reason in r["rejected_for"])
    for setup in filter(None, (got["winner"], got["runner_up"])):
        saved = store.get(setup["model_id"])
        assert not setup["brim_mm"] or slicing.slice_model(saved, a1, saved.settings).has_brim


def test_repeated_slices_come_from_the_cache(stored, a1, monkeypatch):
    model = stored(shapes.cube())
    first = slicing.slice_model(model, a1)
    monkeypatch.setattr(slicing, "_run", lambda *a: pytest.fail("sliced again"))
    assert slicing.slice_model(model, a1).seconds == first.seconds


def test_too_big_and_failed_slices_are_reported(stored, a1):
    with pytest.raises(UserError, match="does not fit"):
        slicing.slice_model(stored(shapes.oversized()), a1)
    with pytest.raises(OrcaError):
        slicing.slice_model(stored(shapes.cube()), a1, {"layer_height": "5"})
    assert not list((store.home() / "slices").glob("job-*"))


@pytest.mark.parametrize("printer", ["a1", "ender"])
def test_t_shape_uses_less_than_the_printable_default(stored, request, printer):
    limits = rules(request.getfixturevalue(printer))
    got = optimize(stored(shapes.t_shape()), "", 60)
    winner = store.get(got["winner"]["model_id"])
    assert check(winner, limits, Setup(winner.settings["enable_support"] == "1", 0)) == []
    assert got["intended_use"].startswith("functional (assumed")
    # As loaded the default profile prints the arms in mid-air, so the fair baseline adds its supports.
    assert got["default_profile_as_loaded"]["fails"] == ["overhang"]
    assert got["saving_vs_default"]["grams"] > 1
    assert abs(got["saving_vs_default"]["grams_vs_unsupported_default"]) < 0.05
    assert got["runner_up"]["total_g"] >= got["winner"]["total_g"]


def test_needed_material_is_explained(stored, a1):
    """A cross needs supports or a brim however it stands."""
    arms = shapes.block(60, 8, 8, (0, 0, 26)) + shapes.block(8, 60, 8, (0, 0, 26)) + shapes.block(8, 8, 60)
    got = optimize(stored(shapes.to_mesh(arms)), "decorative", 60)
    assert got["winner"]["supports_g"] > 0
    assert any("supports: overhang" in why for why in got["extra_material_needed_because"])


def test_load_bearing_uses_more_material(stored, a1):
    model = stored(shapes.cube())
    light, strong = (optimize(model, use, 60)["winner"] for use in ("decorative", "load-bearing"))
    assert strong["walls"] == 6 and strong["total_g"] > light["total_g"]


def test_thin_walls_are_still_reported(stored, a1):
    got = optimize(stored(shapes.thin_box()), "", 60)
    assert [f["code"] for f in got["still_failing"]] == ["thin_wall"]


def test_exported_project_reopens_with_its_settings(stored, a1, tmp_path):
    got = slicing.slice_model(stored(shapes.t_shape()), a1, {"enable_support": "1"})
    with zipfile.ZipFile(got.project) as z:
        config = json.loads(z.read("Metadata/project_settings.config"))
    assert config["printer_settings_id"] == a1["machine"] and config["enable_support"] == "1"
    assert set(config["different_settings_to_system"][0].split(";")) == {"enable_support", "enable_prime_tower"}  # OrcaSlicer turns the tower off for one filament
    command = [str(find_orca()), "--datadir", str(tmp_path / "data"), "--slice", "0", "--export-statistics", "--outputdir", str(tmp_path), str(got.project)]
    assert subprocess.run(command, cwd=tmp_path, timeout=60).returncode == 0
    again = json.loads((tmp_path / "plate_1.statistics.json").read_text())["summary"]
    assert again["weight"] == pytest.approx(got.grams, abs=0.01)
    _, parts, scale = read(str(got.project))  # and print-prep can load what it exports
    assert scale == 1 and parts[0].mesh.extents == pytest.approx([50, 10, 35], abs=0.01)


def test_default_rules_without_a_printer():
    assert rules(None) == Rules()


def test_the_slicers_own_reason_is_shown(stored, a1):
    apart = stored(shapes.to_mesh(shapes.block(10, 10, 10) + shapes.block(10, 10, 10, (0, 0, 30))))
    with pytest.raises(slicing.OrcaError, match="empty layers"):
        slicing.slice_model(apart, a1)


def test_a_lighter_setup_with_a_shape_problem_is_offered_not_chosen(stored, a1):
    """The bracket's 0.3 mm fin is only printable lying flat, which costs much more support."""
    path, parts, _ = read(str(Path(__file__).parents[1] / "examples" / "bracket.stl"))
    out = optimize(stored(parts[0].mesh), "", 90)
    other = out["lighter_but_fails_a_limit"]
    assert out["still_failing"] == [] and other["total_g"] < out["winner"]["total_g"]
    assert [f["code"] for f in other["fails"]] == ["thin_wall"]
    assert slicing.slice_model(store.get(other["model_id"]), a1, store.get(other["model_id"]).settings).grams == pytest.approx(other["total_g"], abs=0.01)


def test_toppling_orientations_skip_the_slow_check_and_a_short_budget_says_so(stored, a1, monkeypatch):
    model, limits, layered = stored(shapes.t_shape()), rules(a1), []
    real = optimizer.check.check

    def counted(m, *args, **kw):
        if kw.get("layers", True):
            layered.append(m)
        return real(m, *args, **kw)

    monkeypatch.setattr(optimizer.check, "check", counted)
    use, process = optimizer.USES["functional"], {}
    fallen = optimizer.turned(stored(leaning()), np.array([0, 0, -1.0]))
    (only,) = optimizer._setups(fallen, "as loaded", limits, use, process)
    assert "tips_over" in {f.code for f in only.findings} and not layered
    with pytest.raises(UserError, match="larger time_budget_s"):
        optimize(model, "", 0.01)


def leaning():
    """A small foot with a heavy arm far to one side."""
    foot = trimesh.creation.box((10, 10, 20), transform=trimesh.transformations.translation_matrix((0, 0, 10)))
    arm = trimesh.creation.box((120, 10, 10), transform=trimesh.transformations.translation_matrix((55, 0, 24)))
    return trimesh.boolean.union([foot, arm])


def test_a_failed_start_is_tried_again_once(monkeypatch, tmp_path):
    starts = []

    def broken(*args, **kwargs):
        starts.append(args)
        raise OSError("0xc007001a")

    monkeypatch.setattr(slicing.subprocess, "run", broken)
    monkeypatch.setattr(slicing.time, "sleep", lambda s: None)
    with pytest.raises(OrcaError, match="could not be started"):
        slicing._run(["orca"], tmp_path, 5)
    assert len(starts) == 2
