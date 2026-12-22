"""The MCP server: tool definitions only, the work happens in the other modules."""

import shutil
from pathlib import Path
from typing import Annotated, Any, Literal

import anyio
from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
from mcp.server.mcpserver import Context, Image, MCPServer
from mcp.server.mcpserver.resolve import Elicit, Resolve
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field, create_model

from . import check, geometry, load, materials, optimize, printer, render, repair, slicing, store
from .store import Model, Part, UserError

server = MCPServer(
    "print-prep",
    instructions=(
        "Prepares 3D models for FDM printing with OrcaSlicer. Usual order: set_printer, load_model, inspect_model, "
        "render_model, check_printability, assign_materials if asked, optimize_print, export_print. "
        "Lengths are millimetres and mass is grams. Tools that change geometry return a new model_id and keep the old one."
    ),
)
READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
STEP = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)


def can_ask(ctx: Context) -> bool:
    """Whether this client shows forms."""
    asks = ctx.client_capabilities.elicitation if ctx.client_capabilities else None
    return asks is not None and (asks.form is not None or asks.url is None)


# --- set_printer -------------------------------------------------------------


def _pick(name: str, options: list[str]) -> Any:
    return (Literal[tuple(options)], Field(title=name.replace("_", " ").capitalize()))


def _wants_printer(brand: str, model: str, nozzle: str, filament_slots: int, change: bool) -> bool:
    return change or bool(brand or model or nozzle or filament_slots) or store.load_printer() is None


def ask_brand(brand: str, model: str, nozzle: str, filament_slots: int, change: bool, ctx: Context) -> Elicit[BaseModel] | str | None:
    if not _wants_printer(brand, model, nozzle, filament_slots, change):
        return None
    vendor, _ = printer.match(brand, model)
    if vendor or not can_ask(ctx):
        return vendor
    return Elicit("Which brand is your 3D printer?", create_model("Brand", brand=_pick("brand", printer.brands())))


Brand = Annotated[ElicitationResult[BaseModel], Resolve(ask_brand)]


def _vendor_of(answer: Any) -> str | None:
    if not isinstance(answer, AcceptedElicitation):
        return None
    if isinstance(answer.data, BaseModel):
        return printer.match(answer.data.brand, "")[0]
    return answer.data


def ask_model(model: str, vendor: Brand, ctx: Context) -> Elicit[BaseModel] | str | None:
    name = _vendor_of(vendor)
    if not name:
        return None
    known = printer.match(name, model)[1]
    if known or not can_ask(ctx):
        return known
    return Elicit(f"Which {printer.LABELS.get(name, name)} printer?", create_model("Model", model=_pick("model", printer.models(name))))


PrinterModel = Annotated[ElicitationResult[BaseModel], Resolve(ask_model)]


def _model_of(answer: Any) -> str | None:
    if not isinstance(answer, AcceptedElicitation):
        return None
    return answer.data.model if isinstance(answer.data, BaseModel) else answer.data


def ask_details(nozzle: str, filament_slots: int, vendor: Brand, model: PrinterModel, ctx: Context) -> Elicit[BaseModel] | None:
    name = _model_of(model)
    if not name or not can_ask(ctx):
        return None
    sizes, fields = printer.nozzles(_vendor_of(vendor), name), {}
    if nozzle not in sizes:
        fields["nozzle"] = _pick("nozzle", sizes)
    if not filament_slots:
        slots = Field(ge=1, le=printer.MAX_SLOTS, title="Filament slots", description="1 without a filament changer")
        fields["filament_slots"] = (int, slots)
    return Elicit(f"Nozzle and filament slots of your {name}?", create_model("Details", **fields)) if fields else None


@server.tool(annotations=STEP)
def set_printer(
    vendor: Brand,
    chosen: PrinterModel,
    details: Annotated[ElicitationResult[BaseModel], Resolve(ask_details)],
    ctx: Context,
    brand: str = "",
    model: str = "",
    nozzle: str = "",
    filament_slots: int = 0,
    change: bool = False,
) -> dict[str, Any]:
    """Choose the printer whose OrcaSlicer profile every other tool uses.

    Call with no arguments to use the saved printer, or to ask the user when none is saved. Pass only what the user
    said (for example model="Bambu Lab A1", nozzle="0.4", filament_slots=4); a form asks for the rest. Use change=true
    when the user wants another printer. If the result is needs_input, ask the user in chat for what is missing and
    call again. Never guess a printer.
    """
    if not _wants_printer(brand, model, nozzle, filament_slots, change):
        return {"status": "saved printer", **printer.describe(printer.current())}
    maker, name = _vendor_of(vendor), _model_of(chosen)
    if isinstance(details, AcceptedElicitation) and details.data:
        nozzle = getattr(details.data, "nozzle", nozzle)
        filament_slots = getattr(details.data, "filament_slots", filament_slots)
    missing = {}
    if not maker:
        missing["brand"] = printer.brands()
    elif not name:
        missing["model"] = printer.models(maker)
    else:
        if nozzle not in printer.nozzles(maker, name):
            missing["nozzle"] = printer.nozzles(maker, name)
        if not filament_slots:
            missing["filament_slots"] = f"1 to {printer.MAX_SLOTS}; 1 without a filament changer"
    if missing:
        actions = [a.action for a in (vendor, chosen, details) if not isinstance(a, AcceptedElicitation)]
        reason = {"decline": "the user declined the form", "cancel": "the user closed the form"}.get(actions[0] if actions else "", "the client cannot show forms")
        return {"status": "needs_input", "reason": reason, "missing": missing, "printer_changed": False}
    return {"status": "saved", **printer.describe(printer.choose(maker, name, nozzle, filament_slots))}


# --- look at a model -----------------------------------------------------------


@server.tool(annotations=STEP)
def load_model(path: str, unit: Literal["", "mm", "cm", "m", "inch"] = "") -> dict[str, Any]:
    """Load an STL, OBJ or 3MF file and get its model_id and size.

    STL and OBJ store no unit, so millimetres are assumed. If unit_warnings is not empty, confirm the size with the
    user, then load again with the right unit.
    """
    return load.load(path, unit, printer.rules(store.load_printer()))[1]


@server.tool(annotations=READ)
def inspect_model(model_id: str) -> dict[str, Any]:
    """Describe a shape in numbers: size, volume, bodies, symmetry, holes, flat faces and wall thickness.

    Regions have ids such as hole-1, flat-3 or protrusion-2 (a solid piece that sticks out, like a foot or a boss).
    Other tools accept these ids. They belong to this model_id only. Use render_model to see where they are.
    """
    return geometry.inspect(store.get(model_id))


@server.tool(annotations=READ)
def render_model(
    model_id: str,
    views: list[Literal["front", "back", "left", "right", "top", "bottom", "iso", "iso_back", "iso_below"]] | None = None,
    angle: tuple[float, float] | None = None,
    regions: list[str] | None = None,
    show: Literal["", "thin_walls", "overhangs", "materials"] = "",
    section_axis: Literal["", "x", "y", "z"] = "",
    section_at: float = 0,
) -> Image:
    """See the model. Use it to match the user's words ("the handle") to region ids, and to show choices to the user.

    regions are coloured and labelled with their ids. angle is a custom camera as [azimuth, elevation] in degrees.
    section_axis with section_at cuts the model open at that coordinate, in mm.
    """
    limits = printer.rules(store.load_printer())
    data = render.render(
        store.get(model_id),
        [*(views or []), *([list(angle)] if angle else [])],
        regions,
        show,
        (section_axis, section_at) if section_axis else None,
        overhang_deg=limits.overhang_deg,
        line_width=limits.line_width,
    )
    return Image(data=data, format="png")


@server.tool(annotations=READ)
def check_printability(model_id: str, supports: bool = False, brim_mm: Annotated[float, Field(ge=0, le=30)] = 0) -> dict[str, Any]:
    """List what would make this model fail as it stands now, worst first, with measured values and limits.

    supports and brim_mm check it as if the slicer added them. `fix` says what removes a finding; repair and geometry
    need a change to the model, the others are slicer choices that optimize_print makes.
    """
    limits = printer.rules(store.load_printer())
    found = check.check(store.get(model_id), limits, check.Setup(supports, brim_mm))
    return {
        "model_id": model_id,
        "limits_from": limits.source,
        "findings": [f.as_dict() for f in found[:40]],
        "findings_not_listed": max(0, len(found) - 40),
        "printable": not found,
        "needs_a_real_print_to_confirm": "bed adhesion, stability, bridge sag and surface quality",
    }


@server.tool(annotations=STEP)
def repair_model(model_id: str) -> dict[str, Any]:
    """Fix open edges, flipped normals, duplicate faces and overlapping shells. Returns a new model_id.

    Reports how much the volume and size changed. Tell the user when `closed` is false or intersections are left.
    """
    old = store.get(model_id)
    fixed = [(p, *repair.repair_mesh(p.mesh)) for p in old.parts]
    parts = [Part(p.name, mesh, p.slot) for p, mesh, _ in fixed]
    new = store.save(Model(parts, old.model_id, "repair", old.materials, old.settings, old.notes), model_id)
    return {"model_id": new.model_id, "repaired_from": model_id, "parts": {p.name: report for p, _, report in fixed}}


# --- materials -----------------------------------------------------------------


class Assignment(BaseModel):
    """One piece of the model and the filament it gets."""

    material: str = Field(description='What the user said, such as "TPU", or a full OrcaSlicer preset name')
    region: str = Field("", description="A body or protrusion id from inspect_model")
    box: list[list[float]] | None = Field(None, description="Instead of region: [[xmin, ymin, zmin], [xmax, ymax, zmax]] in mm")
    slot: int = Field(0, ge=0, le=printer.MAX_SLOTS, description="Filament slot; 0 picks one. Set it for two colours of one material")


@server.tool(annotations=STEP)
def assign_materials(model_id: str, assignments: Annotated[list[Assignment], Field(min_length=1, max_length=64)], rest: str = "") -> dict[str, Any]:
    """Give parts of a model their own filament. Returns a new model_id.

    A region of a single solid is first cut into its own body, with no gap. rest is the material of everything else;
    leave it empty for the printer's default. Show the user render_model with the regions highlighted when the choice
    is not obvious, and pass on every warning. Run optimize_print afterwards.
    """
    return materials.assign(store.get(model_id), printer.current(), [a.model_dump() for a in assignments], rest)[1]


# --- slice ---------------------------------------------------------------------

UNVERIFIED = "bed adhesion, support removal, fit and strength; time and grams are the slicer's estimate"


def _setup_of(model: Model) -> check.Setup:
    s = model.settings
    return check.Setup(s.get("enable_support") == "1", float(s.get("brim_width", 0)) if s.get("brim_type") == "outer_only" else 0)


def _slicer_warnings(model: Model) -> list[dict]:
    found = check.check(model, printer.rules(store.load_printer()), _setup_of(model))
    return [f.as_dict() for f in found[:10]]


@server.tool(annotations=STEP)
def slice_and_estimate(model_id: str) -> dict[str, Any]:
    """Slice with the active printer profile and return time and grams, split by purpose and by filament.

    Uses the settings optimize_print stored with this model_id, or the plain default profile when there are none.
    Always take print time and grams from here or from optimize_print, never from a guess.
    """
    model, active = store.get(model_id), printer.current()
    result = slicing.slice_model(model, active, model.settings)
    return {
        "model_id": model_id,
        **result.as_dict(),
        "profile": f"{active['machine']} / {active['process']}",
        "changed_settings": model.settings or "none: plain default profile",
        "slicer": result.slicer,
        "findings_with_these_settings": _slicer_warnings(model),
        "needs_a_real_print_to_confirm": UNVERIFIED,
    }


@server.tool(annotations=STEP)
def optimize_print(
    model_id: str,
    ctx: Context,
    intended_use: Literal["", "decorative", "functional", "load-bearing"] = "",
    time_budget_s: Annotated[float, Field(ge=10, le=900)] = 120,
) -> dict[str, Any]:
    """Find the setup that uses the least filament and still meets the printability limits.

    Slices several orientations, support types, brims, walls and infills, and stores the winner and runner-up as new
    model_ids with their settings. Leave intended_use empty if the user has not said it: functional is then assumed,
    and you should tell them. Call the result the lowest of the candidates tried, not optimal.
    """

    def progress(done: float, total: float, message: str) -> None:
        anyio.from_thread.run(ctx.report_progress, done, total, message)

    return optimize.optimize(store.get(model_id), intended_use, time_budget_s, progress)


@server.tool(annotations=STEP)
def export_print(model_id: str, path: str, overwrite: bool = False) -> dict[str, Any]:
    """Write a 3MF with orientation, materials and settings that opens in OrcaSlicer ready to print.

    path is where to write it, ending in .3mf. An existing file is kept unless overwrite is true, which needs the
    user's agreement.
    """
    model, active = store.get(model_id), printer.current()
    target = Path(path).expanduser().resolve()
    if target.suffix.lower() != ".3mf":
        raise UserError("path must end in .3mf")
    if not target.parent.is_dir():
        raise UserError(f"Folder not found: {target.parent}")
    if target.exists() and not overwrite:
        raise UserError(f"{target} already exists. Ask the user before calling again with overwrite=true, or use another name.")
    result = slicing.slice_model(model, active, model.settings)
    shutil.copyfile(result.project, target)
    return {
        "file": str(target),
        "model_id": model_id,
        **result.as_dict(),
        "profile": f"{active['machine']} / {active['process']}",
        "settings": model.settings or "plain default profile",
        "slicer": result.slicer,
        "findings_with_these_settings": _slicer_warnings(model),
        "needs_a_real_print_to_confirm": UNVERIFIED,
    }


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
