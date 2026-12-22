import pytest
import shapes

from print_prep import geometry, materials, slicing, store
from print_prep.optimize import optimize
from print_prep.store import UserError


def feet(model):
    return [r.id for r in geometry.regions(model) if r.kind == "protrusion"]


def assign(model, printer, regions, material="TPU", rest="PLA"):
    return materials.assign(model, printer, [{"region": r, "material": material} for r in regions], rest)


def test_tpu_feet_are_cut_off_without_gaps(stored, a1):
    model = stored(shapes.footed_plate())
    new, report = assign(model, a1, feet(model))
    assert report["volume_change_mm3"] == pytest.approx(0, abs=0.01)
    assert [p.slot for p in new.parts].count(2) == 4 and len(new.parts) == 5
    solids = [geometry.to_solid(p.mesh) for p in new.parts]
    assert all(solids[0].min_gap(s, 1) == pytest.approx(0, abs=1e-3) and (solids[0] ^ s).volume() < 1e-3 for s in solids[1:])
    assert "TPU" in new.materials[2] and "PLA" in new.materials[1]
    assert any("filament changers" in w for w in report["warnings"])
    assert any("bond poorly" in w for w in report["warnings"])
    assert len(store.get(model.model_id).parts) == 1  # the original is untouched


def test_two_filaments_slice_with_waste_counted(stored, a1):
    model = stored(shapes.footed_plate())
    new, _ = assign(model, a1, feet(model))
    got = optimize(new, "", 60)["winner"]
    by_slot = {f["slot"]: f for f in got["filaments"]}
    assert "TPU" in by_slot[2]["filament"] and by_slot[2]["model_g"] > 0.5
    assert got["filament_change_waste_g"] > 0 and got["filament_changes"] >= 1


def test_bodies_and_boxes_can_be_assigned(stored, a1):
    two = stored(shapes.two_bodies())
    new, _ = assign(two, a1, ["body-2"], "PETG")
    assert sorted(round(p.mesh.volume) for p in new.parts) == [1000, 2000]
    new, report = materials.assign(stored(shapes.cube()), a1, [{"box": [[-20, -20, 15], [20, 20, 30]], "material": "PLA", "slot": 2}], "PLA")
    assert [round(p.mesh.volume) for p in new.parts] == [6000, 2000] and report["warnings"] == []


def test_incompatible_temperatures_match_the_slicer(stored, a1):
    new, report = assign(stored(shapes.two_bodies()), a1, ["body-2"], "PETG")
    refused = any("incompatible nozzle temperatures" in w for w in report["warnings"])
    try:
        slicing.slice_model(new, a1)
        assert not refused
    except slicing.OrcaError as error:
        assert refused and "temperature" in str(error)


def test_too_many_materials_and_bad_requests(stored, ender):
    model = stored(shapes.footed_plate())
    _, report = assign(model, ender, feet(model))
    assert any("needs filament slot 2" in w for w in report["warnings"])
    with pytest.raises(UserError, match="only a surface"):
        assign(model, ender, ["flat-1"])
    with pytest.raises(UserError, match="No filament preset"):
        assign(model, ender, feet(model), "unobtainium")
    with pytest.raises(UserError, match="does not overlap"):
        materials.assign(model, ender, [{"box": [[90, 90, 90], [99, 99, 99]], "material": "TPU"}], "")


def two_colours(stored, printer, size):
    model = stored(shapes.to_mesh(shapes.block(size, size, 4)))
    return materials.assign(model, printer, [{"box": [[-200, -200, 2], [0, 200, 4]], "material": "PLA", "slot": 2}], "PLA")[0]


@pytest.mark.parametrize("which", ["a1", "ender"])
def test_two_colours_of_one_preset_get_a_prime_tower(stored, which, request):
    printer = request.getfixturevalue(which) | {"slots": 2}
    assert slicing.slice_model(two_colours(stored, printer, 60), printer).waste > 0.5


def test_no_room_for_the_prime_tower_is_explained(stored, a1):
    with pytest.raises(slicing.OrcaError, match="no room on the bed for the prime tower"):
        slicing.slice_model(two_colours(stored, a1, 215), a1)
