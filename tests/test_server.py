"""The server through a real MCP client, on the new and the older protocol."""

import json

import pytest
import shapes
from mcp import Client
from mcp_types import ElicitResult

from print_prep.server import server

NEW, OLD = "2026-07-28", "legacy"
ANSWERS = {"brand": "Bambu Lab", "model": "Bambu Lab A1", "nozzle": "0.4", "filament_slots": 4}


class User:
    """Answers every form the same way and remembers the questions."""

    def __init__(self, action="accept"):
        self.action, self.asked = action, []

    async def __call__(self, ctx, params):
        fields = list(params.requested_schema["properties"])
        self.asked.append(fields)
        return ElicitResult(action=self.action, content={f: ANSWERS[f] for f in fields} if self.action == "accept" else None)


async def call(client, name, **args):
    result = await client.call_tool(name, args)
    assert not result.is_error, result.content
    return result.structured_content or json.loads(result.content[0].text)


@pytest.mark.parametrize("mode", [NEW, OLD])
async def test_printer_form_is_asked_once(mode):
    user = User()
    async with Client(server, mode=mode, elicitation_callback=user) as client:
        got = await call(client, "set_printer")
        assert got["status"] == "saved" and got["machine_profile"] == "Bambu Lab A1 0.4 nozzle" and got["filament_slots"] == 4
        assert user.asked == [["brand"], ["model"], ["nozzle", "filament_slots"]]
        assert (await call(client, "set_printer"))["status"] == "saved printer"
        assert len(user.asked) == 3


@pytest.mark.parametrize("mode", [NEW, OLD])
@pytest.mark.parametrize("action", ["decline", "cancel"])
async def test_refusing_the_form_sets_nothing(mode, action, home):
    async with Client(server, mode=mode, elicitation_callback=User(action)) as client:
        got = await call(client, "set_printer")
    assert got["status"] == "needs_input" and "Bambu Lab" in got["missing"]["brand"]
    assert action[:5] in got["reason"] or "closed" in got["reason"]
    assert not (home / "printer.json").exists()


@pytest.mark.parametrize("mode", [NEW, OLD])
async def test_client_without_forms(mode, home):
    async with Client(server, mode=mode) as client:
        got = await call(client, "set_printer", model="Bambu Lab A1")
        assert got["status"] == "needs_input" and set(got["missing"]) == {"nozzle", "filament_slots"}
        assert not (home / "printer.json").exists()
        got = await call(client, "set_printer", model="Bambu Lab A1", nozzle="0.4", filament_slots=4)
        assert got["status"] == "saved"
        got = await call(client, "set_printer", brand="Nonsense")
        assert got["status"] == "needs_input" and "brand" in got["missing"]
        assert (await call(client, "set_printer"))["printer"] == "Bambu Lab A1"


async def test_form_asks_only_for_what_is_missing():
    user = User()
    async with Client(server, mode=NEW, elicitation_callback=user) as client:
        await call(client, "set_printer", brand="bambu", model="A1", filament_slots=1)
    assert user.asked == [["nozzle"]]


async def test_load_inspect_render_check_repair(tmp_path):
    shapes.broken_cube().export(tmp_path / "broken.stl")
    async with Client(server) as client:
        loaded = await call(client, "load_model", path=str(tmp_path / "broken.stl"))
        assert loaded["size_mm"] == [20, 20, 20] and loaded["unit_warnings"] == []
        first = loaded["model_id"]
        assert (await call(client, "check_printability", model_id=first))["findings"][0]["code"] == "non_manifold"
        fixed = await call(client, "repair_model", model_id=first)
        assert fixed["model_id"] != first
        assert (await call(client, "check_printability", model_id=fixed["model_id"]))["printable"]
        assert not (await call(client, "inspect_model", model_id=first))["watertight"]  # the original is untouched
        image = await client.call_tool("render_model", {"model_id": first, "regions": ["flat-1"]})
        assert image.content[0].mime_type == "image/png"


@pytest.mark.parametrize(("scale", "hint"), [(1 / 25.4, "25.4x"), (1 / 1000, "metres"), (25.4, "25.4x"), (1000, "1000x")])
async def test_unit_mistakes_are_flagged(tmp_path, scale, hint):
    shapes.cube().apply_scale(scale).export(tmp_path / "c.stl")
    async with Client(server) as client:
        await call(client, "set_printer", model="Bambu Lab A1", nozzle="0.4", filament_slots=4)
        got = await call(client, "load_model", path=str(tmp_path / "c.stl"))
    assert any(hint in w for w in got["unit_warnings"])


async def test_bad_files_are_refused(tmp_path):
    (tmp_path / "a.exe").write_bytes(b"x")
    (tmp_path / "bad.3mf").write_bytes(b"not a zip")
    (tmp_path / "bad.stl").write_bytes(b"\xff" * 200)
    async with Client(server) as client:
        for path in ("a.exe", "bad.3mf", "bad.stl", "missing.stl"):
            result = await client.call_tool("load_model", {"path": str(tmp_path / path)})
            assert result.is_error and "Traceback" not in result.content[0].text, path
        result = await client.call_tool("inspect_model", {"model_id": "../../printer"})
        assert result.is_error and "Unknown model_id" in result.content[0].text


async def test_optimize_and_export(tmp_path):
    shapes.t_shape().export(tmp_path / "t.stl")
    steps = []

    async def progress(done, total, message):
        steps.append((done, total))

    async with Client(server) as client:
        result = await client.call_tool("slice_and_estimate", {"model_id": "t-1"})
        assert result.is_error
        loaded = await call(client, "load_model", path=str(tmp_path / "t.stl"))
        result = await client.call_tool("optimize_print", {"model_id": loaded["model_id"]})
        assert result.is_error and "set_printer" in result.content[0].text
        await call(client, "set_printer", model="Bambu Lab A1", nozzle="0.4", filament_slots=4)
        plain = await call(client, "slice_and_estimate", model_id=loaded["model_id"])
        assert plain["findings_with_these_settings"][0]["code"] == "overhang" and "OrcaSlicer 2." in plain["slicer"]
        result = await client.call_tool("optimize_print", {"model_id": loaded["model_id"]}, progress_callback=progress)
        best = result.structured_content["winner"]
        assert steps and steps[-1][0] == steps[-1][1]
        target = str(tmp_path / "out.3mf")
        done = await call(client, "export_print", model_id=best["model_id"], path=target)
        assert done["total_g"] == best["total_g"] and done["findings_with_these_settings"] == []
        result = await client.call_tool("export_print", {"model_id": best["model_id"], "path": target})
        assert result.is_error and "already exists" in result.content[0].text
