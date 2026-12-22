"""Parts built from measurements."""

import json
import zipfile

import numpy as np
import pytest
from mcp import Client
from pydantic import TypeAdapter, ValidationError

from print_prep import design, edit, geometry, materials, plate, store
from print_prep.check import Rules
from print_prep.load import load
from print_prep.optimize import optimize
from print_prep.server import server
from print_prep.slicing import slice_model
from print_prep.store import UserError

FEATURES = TypeAdapter(list[design.AnyFeature])
PLATE = {"id": "plate", "type": "box", "size": [40, 30, 6]}


def values(**given):
    return [{"name": k, "value": v, "source": "user", "why": ""} for k, v in given.items()]


def make(*features, **parameters):
    return design.build("part", values(**parameters or {"x": 1}), [f.model_dump() for f in FEATURES.validate_python(features)], None)


def holes(model):
    return sorted((r.info["diameter"], r.info["depth"]) for r in geometry.regions(model) if r.kind == "hole")


def test_measurements_come_out_exactly():
    model, report = make(
        PLATE | {"size": ["w", "d", "t"]},
        {"id": "through", "type": "hole", "diameter": "bolt + 2*clearance", "at": [["-w/4", 0, "t"], ["w/4", 0, "t"]]},
        {"id": "blind", "type": "hole", "diameter": 4, "depth": 3, "at": [0, 0, "t"]},
        w=40, d=30, t=6, bolt=5,
    )  # fmt: skip
    assert report["size_mm"] == [40, 30, 6] and np.allclose(holes(model), [(4, 3), (5.4, 6), (5.4, 6)], atol=0.02)
    assert report["volume_mm3"] == pytest.approx(7200 - np.pi * (2 * 2.7**2 * 6 + 4 * 3), abs=0.02)
    assert report["parameters"]["clearance"] == 0.2 and "not measured" in report["assumed_tell_the_user"]["clearance"]


@pytest.mark.parametrize(
    ("feature", "volume", "low", "high"),
    [
        ({"type": "box", "size": [10, 20, 5], "at": [1, 2, 3]}, 1000, (-4, -8, 3), (6, 12, 8)),
        ({"type": "box", "size": [10, 20, 5], "corner_radius": 2}, 1000 - (4 - np.pi) * 4 * 5, (-5, -10, 0), (5, 10, 5)),
        ({"type": "cylinder", "diameter": 10, "height": 8, "direction": "-x"}, np.pi * 200, (-8, -5, -5), (0, 5, 5)),
        ({"type": "cylinder", "diameter": 10, "top_diameter": 0, "height": 12}, np.pi * 100, (-5, -5, 0), (5, 5, 12)),
        ({"type": "extrude", "plane": "xz", "points": [[0, 0], [10, 0], [0, 6]], "height": 4}, 120, (0, 0, 0), (10, 4, 6)),
        ({"type": "extrude", "plane": "yz", "points": [[0, 0], [0, 6], [10, 0]], "height": 4}, 120, (0, 0, 0), (4, 10, 6)),
        ({"type": "extrude", "points": [[0, 0], [10, 0], [0, 6]], "height": 4, "rotate": [0, 0, 90]}, 120, (-6, 0, 0), (0, 10, 4)),
        ({"type": "revolve", "points": [[3, 0], [5, 0], [5, 7], [3, 7]]}, np.pi * 16 * 7, (-5, -5, 0), (5, 5, 7)),
    ],
)
def test_every_shape_has_the_right_volume_and_place(feature, volume, low, high):
    model, report = make({"id": "a", **feature})
    assert report["volume_mm3"] == pytest.approx(volume, abs=0.01)
    assert np.allclose(model.merged().bounds, (low, high), atol=0.02)


DRILLED = 7200 - np.pi * 4 * 6
HOLE = {"id": "h", "type": "hole", "diameter": 4, "at": [0, 0, 6]}


@pytest.mark.parametrize(
    ("feature", "volume"),
    [
        (HOLE, DRILLED),
        (HOLE | {"counterbore": {"diameter": 8, "depth": 2}}, DRILLED - np.pi * (16 - 4) * 2),
        (HOLE | {"countersink": {"diameter": 8}}, DRILLED - np.pi / 3 * 2 * (16 + 8 + 4) + np.pi * 4 * 2),
        ({"id": "c", "type": "chamfer", "size": 1, "side": "+z", "parallel_to": "x"}, 7200 - 40),
        ({"id": "c", "type": "chamfer", "size": 1, "near": [[0, 15, 6]]}, 7200 - 20),
        ({"id": "s", "type": "shell", "thickness": 2, "open": ["+z"]}, 7200 - 36 * 26 * 4),
        ({"id": "s", "type": "shell", "thickness": 2}, 7200 - 36 * 26 * 2),
    ],
)
def test_screw_heads_edges_and_hollows(feature, volume):
    assert make(PLATE, feature)[1]["volume_mm3"] == pytest.approx(volume, abs=0.05)


@pytest.mark.parametrize(
    ("features", "message"),
    [
        ([{"id": "h", "type": "hole", "diameter": 4}], "must add material"),
        ([PLATE, {"id": "b", "type": "box", "size": [5, 5, 5], "at": [90, 0, 0]}], "2 separate bodies. Look at b"),
        ([PLATE, {"id": "h", "type": "hole", "diameter": 4, "at": [90, 0, 6]}], "'h': it changes nothing"),
        ([PLATE, {"id": "r", "type": "round", "size": 50}], "'r': 50 mm does not fit"),
        ([PLATE, {"id": "r", "type": "round", "size": 1, "near": [[0, 0, 50]]}], "no such edge within"),
        ([PLATE, {"id": "p", "type": "extrude", "height": 9, "points": [[0, 0], [9, 9], [9, 0], [0, 9]]}], "'p'"),
        ([PLATE, PLATE], "its own id"),
        ([PLATE, {"id": "e", "type": "box", "size": [40, 30, 6], "at": [40, 30, 0]}, {"id": "b", "type": "box", "size": [80, 60, 2], "at": [20, 15, -1.9]}], r"overlap a little, near \[20.0, 15.0"),
        ([PLATE | {"size": [0, 5, 5]}], "above zero"),
        ([PLATE | {"size": ["wide", 5, 5]}], "Unknown parameter 'wide'"),
        ([PLATE | {"size": ["x*1e9", 5, 5]}], "outside the limit"),
    ],
)
def test_mistakes_name_the_feature_and_the_reason(features, message):
    with pytest.raises(UserError, match=message):
        make(*features)


@pytest.mark.parametrize("text", ["__import__('os')", "(1).real", "x if x else 1", "[1][0]", "x**9", "'a'", "x;x", "1/0", "sqrt(-1)", "open('f')", "(" * 150])
def test_values_cannot_hold_code(text):
    with pytest.raises(UserError):
        design.resolve(values(x=2, y=text))


def test_parameters_refer_to_each_other_but_not_in_circles():
    assert design.resolve(values(a="b*2 + sin(30)", b="min(3, 4)")) == {"a": 6.5, "b": 3}
    with pytest.raises(UserError, match="circle"):
        design.resolve(values(a="b", b="a"))


def test_unknown_fields_are_refused():
    with pytest.raises(ValidationError):
        FEATURES.validate_python([PLATE | {"radius": 3}])


def test_revise_changes_only_what_is_named(a1, tmp_path):
    hole = {"id": "h", "type": "hole", "diameter": "d", "at": [0, 0, 6]}
    first, _ = make(PLATE | {"size": ["w", 30, 6]}, hole, w=40, d=5)
    wide, report = design.revise(first, values(w=60), [], [], None)
    assert report["size_mm"] == [60, 30, 6] and holes(wide)[0][0] == pytest.approx(5, abs=0.02) and holes(first)
    turned = store.get(optimize(wide, "", 60)["winner"]["model_id"])  # orientation does not matter
    solid, _ = design.revise(turned, [], [], ["h"], None)
    assert not holes(solid)
    with pytest.raises(UserError, match="No feature nope"):
        design.revise(wide, [], [], ["nope"], None)
    (tmp_path / "w.step").write_bytes(design.step(turned))
    back, info = load(str(tmp_path / "w.step"), "", Rules())
    assert info["size_mm"] == pytest.approx([60, 30, 6], abs=1e-3) and holes(back)[0] == pytest.approx((5, 6), abs=0.02)


def test_revise_never_loses_a_later_edit(stored):
    first, _ = make(PLATE)
    edited = store.save(edit.edit(first, "scale", "", 2, Rules())[0], "part")
    with pytest.raises(UserError, match=f"changed by edit_model.*{first.model_id}"):
        design.revise(edited, values(x=2), [], [], None)
    with pytest.raises(UserError, match="not made with design_part"):
        design.of(stored(first.merged()))


async def test_design_through_the_server(tmp_path):
    async with Client(server) as client:
        result = await client.call_tool("design_part", {
            "name": "Desk hook", "parameters": [{"name": "t", "value": 0.3, "source": "assumed", "why": "thin"}],
            "features": [{"id": "base", "type": "box", "size": [30, 30, 4]}, {"id": "fin", "type": "box", "size": ["t", 20, 10], "at": [0, 0, 4]}],
        })  # fmt: skip
        got = result.structured_content
        assert not result.is_error, result.content
        assert result.content[1].mime_type == "image/png" and got["assumed_tell_the_user"] == {"t": "0.3 mm. thin"}
        assert [f["code"] for f in got["too_thin_or_too_large_to_print"]] == ["thin_wall"]
        better = (await client.call_tool("revise_part", {"model_id": got["model_id"], "parameters": [{"name": "t", "value": 1.2, "source": "user"}]})).structured_content
        assert better["too_thin_or_too_large_to_print"] == [] and better["model_id"] != got["model_id"]
        spec = (await client.call_tool("revise_part", {"model_id": better["model_id"]})).structured_content
        assert spec["model_id"] == better["model_id"] and [f["id"] for f in spec["features"]] == ["base", "fin"]
        target = {"model_id": better["model_id"], "path": str(tmp_path / "hook.step")}
        assert not (await client.call_tool("export_step", target)).is_error and (tmp_path / "hook.step").stat().st_size > 1000
        again = await client.call_tool("export_step", target)
        assert again.is_error and "already exists" in again.content[0].text
        bad = await client.call_tool("design_part", {"name": "x", "parameters": [{"name": "a", "value": "__import__('os')", "source": "user"}], "features": [PLATE]})
        assert bad.is_error and "may only use numbers" in bad.content[0].text


def test_features_can_form_parts_with_their_own_filament_and_colour(a1, tmp_path):
    model, report = make(
        PLATE,
        {"id": "knob", "type": "cylinder", "diameter": 10, "height": 8, "at": [0, 0, 4], "part": "red"},
        {"id": "hole", "type": "hole", "diameter": 4, "at": [0, 0, 12]},
    )
    inside, bore = np.pi * 25 * 2, np.pi * 4
    assert report["parts"] == [p.name for p in model.parts] == ["main", "red"]
    assert [p.mesh.volume for p in model.parts] == pytest.approx([7200 - inside - 4 * bore, np.pi * 25 * 8 - 8 * bore], rel=2e-3)
    items = [{"region": "red", "material": "Bambu PLA Silk", "slot": 2, "colour": "#CC0000"}]
    painted, _ = materials.assign(model, a1, items, "PLA", "#101010")
    assert [p.slot for p in painted.parts] == [1, 2] and painted.notes["colours"] == {"1": "#101010", "2": "#CC0000"}
    every = [{"region": "main", "material": "Bambu PLA Matte", "slot": 1}, *items]
    assert [materials.assign(model, a1, every, "")[0].materials[s] for s in (1, 2)] == ["Bambu PLA Matte @BBL A1", "Bambu PLA Silk @BBL A1"]
    sliced = slice_model(painted, a1)
    assert [f["slot"] for f in sliced.filaments] == [1, 2]
    with zipfile.ZipFile(sliced.project) as z:
        assert json.loads(z.read("Metadata/project_settings.config"))["filament_colour"] == ["#101010", "#CC0000"]
    assert plate.combine([painted, painted], "").notes["colours"] == painted.notes["colours"]
    (tmp_path / "two.step").write_bytes(design.step(model))
    assert sorted(p.name for p in load(str(tmp_path / "two.step"), "", Rules())[0].parts) == ["main", "red"]
    with pytest.raises(UserError, match="'main': later parts cover it"):
        make(PLATE, PLATE | {"id": "over", "size": [50, 50, 10], "part": "red"})
    with pytest.raises(UserError, match="Loose near"):
        make(PLATE, {"id": "far", "type": "box", "size": [5, 5, 5], "at": [90, 0, 0], "part": "red"})
