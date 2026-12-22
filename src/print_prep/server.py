"""The MCP server: tool definitions only, the work happens in the other modules."""

import json
import shutil
import zipfile
from pathlib import Path
from typing import Annotated, Any, Literal

import anyio
import numpy as np
from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
from mcp.server.mcpserver import Context, Image, MCPServer
from mcp.server.mcpserver.resolve import Elicit, Resolve
from mcp_types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BaseModel, Field, create_model

from . import check, connect, design, edit, geometry, load, materials, optimize, plate, preview, printer, render, repair, slicing, smooth, split, store
from .store import Model, Part, UserError

server = MCPServer(
    "print-prep",
    instructions=(
        "Prepares 3D models for FDM printing with OrcaSlicer. Usual order: set_printer, load_model, inspect_model, "
        "render_model, check_printability, assign_materials if asked, optimize_print, export_print. "
        "To make a new part from measurements, use design_part, then revise_part for changes. "
        "To print several models together, use arrange_plate after optimizing each. "
        "edit_model, smooth_model, split_model, add_connectors and make_fit_test change the shape: suggest them when useful, but call "
        "them only when the user asks. "
        "Lengths are millimetres and mass is grams. Tools that change geometry return a new model_id and keep the old one."
    ),
)
READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
STEP = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)


def can_ask(ctx: Context) -> bool:
    """Whether this client shows forms."""
    asks = ctx.client_capabilities.elicitation if ctx.client_capabilities else None
    return asks is not None and (asks.form is not None or asks.url is None)


def shape(model_id: str) -> Model:
    """A stored model that is one object. Plates hold several and can only be drawn, sliced and exported."""
    model = store.get(model_id)
    if plate.is_plate(model):
        raise UserError(f"{model_id} is a plate. Use this tool on a model on it: {', '.join(p.model_id for p in plate.pieces(model))}. Then arrange the plate again.")
    return model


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


def _target(path: str, overwrite: bool, ending: str) -> Path:
    """Where to write a file, checked before the work starts."""
    target = Path(path).expanduser().resolve()
    if target.suffix.lower() != ending:
        raise UserError(f"path must end in {ending}")
    if not target.parent.is_dir():
        raise UserError(f"Folder not found: {target.parent}")
    if target.exists() and not overwrite:
        raise UserError(f"{target} already exists. Ask the user before calling again with overwrite=true, or use another name.")
    return target


# --- look at a model -----------------------------------------------------------


@server.tool(annotations=STEP)
def load_model(path: str, unit: Literal["", "mm", "cm", "m", "inch"] = "") -> dict[str, Any]:
    """Load an STL, OBJ, 3MF or STEP file and get its model_id and size.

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
    return geometry.inspect(shape(model_id))


@server.tool(annotations=READ)
def render_model(
    model_id: str,
    views: list[Literal["front", "back", "left", "right", "top", "bottom", "iso", "iso_back", "iso_below"]] | None = None,
    angle: tuple[float, float] | None = None,
    regions: list[str] | None = None,
    show: Literal["", "thin_walls", "overhangs", "materials", "parts"] = "",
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
    found = check.check(shape(model_id), limits, check.Setup(supports, brim_mm))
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
    old = shape(model_id)
    fixed = [(p, *repair.repair_mesh(p.mesh)) for p in old.parts]
    parts = [Part(p.name, mesh, p.slot) for p, mesh, _ in fixed]
    new = store.save(Model(parts, old.model_id, "repair", old.materials, old.settings, old.notes), model_id)
    return {"model_id": new.model_id, "repaired_from": model_id, "parts": {p.name: report for p, _, report in fixed}}


# --- design a part ---------------------------------------------------------------


def _designed(model: Model, report: dict) -> CallToolResult:
    limits = printer.rules(store.load_printer())
    problems = [f.as_dict() for f in check.check(model, limits, check.Setup(True), layers=False) if f.fix == "geometry"]
    return _reply(report | {"too_thin_or_too_large_to_print": problems[:10]}, render.render(model, ["iso", "iso_below", "front", "right"]))


@server.tool(annotations=STEP)
def design_part(
    name: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9 _-]{0,39}$")],
    parameters: Annotated[list[design.Parameter], Field(min_length=1, max_length=60)],
    features: Annotated[list[design.AnyFeature], Field(min_length=1, max_length=400)],
) -> CallToolResult:
    """Make a new part with exact measurements, only when the user wants one designed. Returns a model_id and a picture.

    parameters name every measurement; mark what the user did not say as assumed, with the reason. features are built
    in order: the first adds material, later ones add, cut, drill, round or hollow. Refer to parameters by name instead
    of repeating numbers. For several filaments or colours give features a part name, then call assign_materials with
    those names. x is right, y is back, z is up, and z = 0 is the bed. All features must end up as one solid;
    make a separate part for each piece. `clearance` is predefined: the gap per side for parts that fit together.
    Look at the picture before showing it, and tell the user every assumed value.
    """
    model, report = design.build(name, [p.model_dump() for p in parameters], [f.model_dump() for f in features], store.load_printer())
    return _designed(model, report)


@server.tool(annotations=STEP)
def revise_part(
    model_id: str,
    parameters: Annotated[list[design.Parameter], Field(max_length=60)] | None = None,
    features: Annotated[list[design.AnyFeature], Field(max_length=400)] | None = None,
    remove: list[str] | None = None,
) -> CallToolResult:
    """Change a part made with design_part and rebuild it as a new model_id. The old one is kept.

    Give only what changes: parameters by name; features by id, where a known id replaces that feature in place and a
    new id is added at the end; remove lists feature ids to drop. With model_id alone, returns the current parameters
    and features.
    """
    old = shape(model_id)
    if not (parameters or features or remove):
        return _reply({"model_id": model_id, **design.of(old)})
    given = [p.model_dump() for p in parameters or []], [f.model_dump() for f in features or []]
    return _designed(*design.revise(old, *given, remove or [], store.load_printer()))


@server.tool(annotations=STEP)
def export_step(model_id: str, path: str, overwrite: bool = False) -> dict[str, Any]:
    """Save a part made with design_part as a STEP file, to open or change it in a CAD program.

    For printing use export_print instead. path must end in .step. An existing file is kept unless overwrite is true,
    which needs the user's agreement.
    """
    target = _target(path, overwrite, ".step")
    target.write_bytes(design.step(shape(model_id)))
    return {"file": str(target), "model_id": model_id}


# --- materials -----------------------------------------------------------------


class Assignment(BaseModel):
    """One piece of the model and the filament it gets."""

    material: str = Field(description='What the user said, such as "TPU", or a full OrcaSlicer preset name')
    region: str = Field("", description="A part name from design_part or load_model, or a body or protrusion id from inspect_model")
    box: list[list[float]] | None = Field(None, description="Instead of region: [[xmin, ymin, zmin], [xmax, ymax, zmax]] in mm")
    slot: int = Field(0, ge=0, le=printer.MAX_SLOTS, description="Filament slot; 0 picks one. Set it for two colours of one material")
    colour: str = Field("", pattern=r"^(#[0-9A-Fa-f]{6})?$", description="Colour of the filament as #RRGGBB, shown in pictures and in OrcaSlicer")


@server.tool(annotations=STEP)
def assign_materials(model_id: str, assignments: Annotated[list[Assignment], Field(min_length=1, max_length=64)], rest: str = "", rest_colour: Annotated[str, Field(pattern=r"^(#[0-9A-Fa-f]{6})?$")] = "") -> dict[str, Any]:
    """Give parts of a model their own filament. Returns a new model_id.

    A region of a single solid is first cut into its own body, with no gap. rest is the material of everything else;
    leave it empty for the printer's default. Show the user render_model with the regions highlighted when the choice
    is not obvious, and pass on every warning. Run optimize_print afterwards.
    """
    return materials.assign(shape(model_id), printer.current(), [a.model_dump() for a in assignments], rest, rest_colour)[1]


# --- slice ---------------------------------------------------------------------

UNVERIFIED = "bed adhesion, support removal, fit and strength; time and grams are the slicer's estimate"


def _setup_of(model: Model) -> check.Setup:
    s = model.settings
    return check.Setup(s.get("enable_support") == "1", float(s.get("brim_width", 0)) if s.get("brim_type") == "outer_only" else 0)


def _slicer_warnings(model: Model) -> list[dict]:
    limits, out = printer.rules(store.load_printer()), []
    for piece in plate.pieces(model):
        where = {"model": piece.model_id} if plate.is_plate(model) else {}
        out += [where | f.as_dict() for f in check.check(piece, limits, _setup_of(piece))[:10]]
    return out[:20]


def _settings(model: Model) -> dict | str:
    if plate.is_plate(model):
        return {p.model_id: p.settings or "plain default profile" for p in plate.pieces(model)}
    return model.settings or "plain default profile"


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
        "changed_settings": _settings(model),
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

    return optimize.optimize(shape(model_id), intended_use, time_budget_s, progress)


@server.tool(annotations=STEP)
def arrange_plate(model_ids: Annotated[list[str], Field(min_length=2, max_length=36)]) -> CallToolResult:
    """Put several models on one plate, so that they print together from one 3MF. Returns a model_id for export_print.

    Give the model_ids that optimize_print returned: each keeps its own orientation, supports, brim, walls and infill.
    Repeat an id to print it more than once. OrcaSlicer chooses the positions; the picture shows them. Models that do
    not fit together are refused.
    """
    active = printer.current()
    model = plate.combine([store.get(i) for i in model_ids], active["filament"])
    result = slicing.slice_model(model, active)
    with zipfile.ZipFile(result.project) as z:
        picture = z.read("Metadata/top_1.png")
    report = {
        "model_id": model.model_id,
        "models": model_ids,
        **result.as_dict(),
        "warnings": materials.warnings(model, active),
        "not_optimized": sorted({p.model_id for p in plate.pieces(model) if not p.settings}),
        "findings_with_these_settings": _slicer_warnings(model),
        "slicer": result.slicer,
        "needs_a_real_print_to_confirm": UNVERIFIED,
    }
    return _reply(report, picture)


@server.tool(annotations=STEP)
def export_print(model_id: str, path: str, overwrite: bool = False) -> dict[str, Any]:
    """Write a 3MF with orientation, materials and settings that opens in OrcaSlicer ready to print.

    path is where to write it, ending in .3mf. An existing file is kept unless overwrite is true, which needs the
    user's agreement.
    """
    model, active = store.get(model_id), printer.current()
    target = _target(path, overwrite, ".3mf")
    result = slicing.slice_model(model, active, model.settings)
    shutil.copyfile(result.project, target)
    return {
        "file": str(target),
        "model_id": model_id,
        **result.as_dict(),
        "profile": f"{active['machine']} / {active['process']}",
        "settings": _settings(model),
        "slicer": result.slicer,
        "findings_with_these_settings": _slicer_warnings(model),
        "needs_a_real_print_to_confirm": UNVERIFIED,
    }


# --- only when the user asks -------------------------------------------------------

ON_REQUEST = {"anthropic/requiresUserInteraction": True}  # Claude Code then prompts for every call, in every mode


class Apply(BaseModel):
    apply: bool = Field(title="Apply this change")


def ask_apply(preview_id: str, ctx: Context) -> Elicit[Apply] | None:
    if not preview_id or not can_ask(ctx):
        return None
    try:
        return Elicit(preview.read(preview_id)["question"], Apply)
    except UserError:
        return None  # the tool body reports it


Answer = Annotated[ElicitationResult[Any], Resolve(ask_apply)]


def _agreed(answer: Any) -> str:
    """Empty when the user said yes in the form, otherwise why not."""
    if not isinstance(answer, AcceptedElicitation):
        return {"decline": "the user declined", "cancel": "the user closed the form"}[answer.action]
    if answer.data is None:
        if preview.without_forms_allowed():
            return ""
        return "this client cannot show forms, so the user could not confirm. See PRINT_PREP_CONFIRM in the README"
    return "" if answer.data.apply else "the user chose not to apply it"


def _apply(action: str, preview_id: str, answer: Any) -> CallToolResult:
    data = preview.read(preview_id, action)
    if reason := _agreed(answer):
        return _reply({"status": "not applied", "reason": reason, "changed": False})
    return _reply({"status": "applied", "model_ids": preview.apply(data), "made_from": data["source"], **data["report"]})


def _reply(report: dict, *images: bytes) -> CallToolResult:
    text = TextContent(type="text", text=json.dumps(report))
    return CallToolResult(content=[text, *(Image(data=i, format="png").to_image_content() for i in images)], structured_content=report)


def _preview(action: str, source: list[str], models: list[tuple[str, Model]], question: str, report: dict, *images: bytes) -> CallToolResult:
    preview_id = preview.create(action, source, models, question, report)
    head = {"status": "preview only, nothing changed", "preview_id": preview_id, "next": "show the image and numbers to the user, then call again with only preview_id; a form asks them to confirm"}
    return _reply(head | report, *images)


@server.tool(annotations=STEP, meta=ON_REQUEST)
def edit_model(
    answer: Answer,
    model_id: str = "",
    action: Literal["", "thicken", "remove", "resize_hole", "scale"] = "",
    region: str = "",
    value: float = 0,
    preview_id: str = "",
) -> CallToolResult:
    """Only when the user asks to change the shape. One small edit with exact measurements.

    thicken: region is a flat face of an even wall, value its new thickness; it grows equally on both sides.
    remove: region is a protrusion or body to take away, or a hole to fill.
    resize_hole: region is a hole between flat faces, value its new diameter.
    scale: value is the factor for the whole model, such as 1.5.
    First call: these arguments, returns a preview with images and the printability before and after. Second call:
    preview_id alone, which asks the user and then creates a new model_id. Region ids change with every new model_id.
    Take value from the user or offer them a choice; never decide a dimension for them. For anything else, such as new
    features, the user needs a CAD program.
    """
    if preview_id:
        return _apply("edit_model", preview_id, answer)
    if not action or (action != "scale" and not region):
        raise UserError("Give action, and region unless action is scale.")
    old = shape(model_id)
    new, report = edit.edit(old, action, region, value, printer.rules(store.load_printer()))
    before = render.render(old, ["iso", "iso_below"], [region] if region else None)
    after = render.render(new, ["iso", "iso_below"])
    what = {
        "thicken": f"Thicken the wall at {region} from {report.get('thickness_before_mm')} to {value:g} mm",
        "remove": f"Remove {region}",
        "resize_hole": f"Change {region} from {report.get('diameter_before_mm')} to {value:g} mm diameter",
        "scale": f"Scale the model by {value:g}",
    }[action]
    return _preview("edit_model", [model_id], [(model_id, new)], f"{what} in {model_id}? The original is kept.", report, before, after)


@server.tool(annotations=STEP, meta=ON_REQUEST)
def smooth_model(
    answer: Answer,
    model_id: str = "",
    regions: list[str] | None = None,
    strength: Literal["light", "medium", "strong"] = "medium",
    keep_sharp: bool = True,
    preview_id: str = "",
) -> CallToolResult:
    """Only when the user asks for smoothing. Smooth a rough surface without changing its volume.

    First call: model_id and options, returns a preview with an image and the largest deviation. Second call:
    preview_id alone, which asks the user and then applies it as a new model_id. regions limits it to those region ids.
    Flat faces, holes and round mating surfaces stay exact unless keep_sharp is false.
    """
    if preview_id:
        return _apply("smooth_model", preview_id, answer)
    old = shape(model_id)
    new, report = smooth.smooth(old, regions or [], strength, keep_sharp)
    gap = np.array([old.merged().extents[0] * 1.2, 0, 0])
    image = preview.picture([("before", old, 0 * gap), ("after", new, gap)])
    question = f"Smooth {model_id} ({strength})? The surface moves by up to {report['max_deviation_mm']} mm. The original is kept."
    return _preview("smooth_model", [model_id], [(model_id, new)], question, report, image)


@server.tool(annotations=STEP, meta=ON_REQUEST)
def split_model(
    answer: Answer,
    model_id: str = "",
    how: Literal["", "fit_printer", "fewer_supports", "plane", "region"] = "",
    normal: Annotated[list[float], Field(min_length=3, max_length=3)] | None = None,
    at: float = 0,
    region: str = "",
    preview_id: str = "",
) -> CallToolResult:
    """Only when the user asks to split the model. Cut it into pieces.

    how: fit_printer proposes cuts that make every piece fit the bed and avoid thin or detailed areas; fewer_supports
    finds the one cut that lowers supports most; plane cuts at dot(normal, point) = at, so normal [0, 0, 1] with at 30
    cuts at z = 30; region cuts off a body or protrusion id. First call: model_id and these, returns a preview with
    images and how each piece should lie on the bed. Second call: preview_id alone, which asks the user and then
    creates one model_id per piece. Pieces keep their place, so add_connectors can join them; do that before
    optimize_print.
    """
    if preview_id:
        return _apply("split_model", preview_id, answer)
    old, limits, extra = shape(model_id), printer.rules(store.load_printer()), {}
    if how == "plane" and normal and np.linalg.norm(normal) > 1e-9:
        size = float(np.linalg.norm(normal))
        cuts = [{"normal": (np.array(normal) / size).round(6).tolist(), "at": round(at / size, 4)}]
        pieces = split.by_plane(old, normal, at / size)
    elif how == "region" and region:
        pieces, cuts = split.by_region(old, region), [{"region": region}]
    elif how == "fit_printer":
        pieces, cuts = split.to_fit(old, limits)
    elif how == "fewer_supports":
        pieces, cuts, extra = split.for_supports(old, limits)
    else:
        raise UserError("Choose how: fit_printer, fewer_supports, plane (with normal and at) or region (with region).")
    report = split.report(old, pieces, cuts, limits) | extra
    middle = old.merged().bounds.mean(0)
    apart = preview.picture([(f"piece {i}", p, 0.4 * (p.merged().bounds.mean(0) - middle)) for i, p in enumerate(pieces, 1)])
    planes = [(c["normal"], c["at"]) for c in cuts if "normal" in c]
    whole = render.render(old, ["iso", "front"], planes=planes)
    question = f"Split {model_id} into {len(pieces)} pieces? The original is kept."
    return _preview("split_model", [model_id], [(f"{model_id}-piece", p) for p in pieces], question, report, whole, apart)


class JointSize(BaseModel):
    """Sizes in mm the user insists on. Leave out what they did not say; fitting values are then chosen."""

    diameter: float | None = Field(None, gt=0, le=50, description="Pin or magnet diameter")
    height: float | None = Field(None, gt=0, le=20, description="Magnet height")
    width: float | None = Field(None, gt=0, le=100, description="Dovetail or clip width")
    length: float | None = Field(None, gt=0, le=100, description="Clip arm length")
    thickness: float | None = Field(None, gt=0, le=10, description="Clip arm thickness")
    undercut: float | None = Field(None, gt=0, le=10, description="How far the clip hooks behind the edge")


@server.tool(annotations=STEP, meta=ON_REQUEST)
def add_connectors(
    answer: Answer,
    piece_a: str = "",
    piece_b: str = "",
    kind: Literal["", "pins", "dovetail", "snap_fit", "screw", "heat_set_insert", "magnet"] = "",
    permanent: bool = False,
    opened_often: bool = False,
    load: Literal["little", "pull_apart", "sideways"] = "little",
    screw_size: Literal["", "M2", "M2.5", "M3", "M4", "M5"] = "",
    sizes: JointSize | None = None,
    preview_id: str = "",
) -> CallToolResult:
    """Only when the user asks for connectors. Join two pieces that share a flat face, such as pieces from split_model.

    Ask the user first: permanent or removable, opened often or not, which way the load pulls, and how much space there
    is. Leave kind empty to get a recommendation from that. piece_a gets the tongue, clip arms or screw thread, piece_b
    the matching holes. First call: the pieces and needs, returns a preview with an image, forces and strain. Second
    call: preview_id alone, which asks the user and then creates new model_ids. Snap-fits that would break are refused
    with the dimension to change. Clearance comes from make_fit_test when it was measured.
    """
    if preview_id:
        return _apply("add_connectors", preview_id, answer)
    a, b, active = shape(piece_a), shape(piece_b), printer.current()
    asked = {k: v for k, v in sizes.model_dump().items() if v} if sizes else {}
    models, report, axis = connect.connect(a, b, active, printer.rules(active), kind, permanent, opened_often, load, screw_size, asked)
    gap = max(12.0, 0.4 * max(m.merged().extents.max() for _, m in models)) * axis
    shifts = [0 * gap, 2 * gap, gap]
    image = preview.picture([(name, m, shift) for (name, m), shift in zip(models, shifts)], ["iso", "iso_below", "front", "right"])
    question = f"Add {report['joint'].replace('_', ' ')} joints between {piece_a} and {piece_b}? The original pieces are kept."
    return _preview("add_connectors", [piece_a, piece_b], models, question, report, image)


def ask_fit(preview_id: str, measured_clearance_mm: float, ctx: Context) -> Elicit[Apply] | None:
    active = store.load_printer()
    if measured_clearance_mm and active and can_ask(ctx):
        return Elicit(f"Save {measured_clearance_mm} mm clearance per side as measured on your {active['model']}?", Apply)
    return ask_apply(preview_id, ctx)


@server.tool(annotations=STEP, meta=ON_REQUEST)
def make_fit_test(
    answer: Annotated[ElicitationResult[Any], Resolve(ask_fit)],
    measured_clearance_mm: Annotated[float, Field(ge=0, le=1)] = 0,
    preview_id: str = "",
) -> CallToolResult:
    """Only when the user asks for a fit test. A small strip of holes and a pin that show which clearance fits.

    Call without arguments for a preview, then with preview_id to create it after the user confirms. Print it with the
    filament and settings of the real parts. When the user says which hole fits best, call with measured_clearance_mm
    set to that hole's clearance: after they confirm, it is saved with the printer and add_connectors uses it.
    """
    if measured_clearance_mm:
        active = printer.current()
        if reason := _agreed(answer):
            return _reply({"status": "not saved", "reason": reason, "changed": False})
        store.save_printer(active | {"clearance_mm": measured_clearance_mm})
        return _reply({"status": "saved", "printer": active["model"], "clearance_mm": measured_clearance_mm})
    if preview_id:
        return _apply("make_fit_test", preview_id, answer)
    model, gaps = connect.fit_test()
    report = {
        "clearance_mm_per_side_by_hole": {f"{i} notch{'es' if i > 1 else ''}": g for i, g in enumerate(gaps, 1)},
        "size_mm": model.merged().extents.round(1).tolist(),
        "how_to_use": "print it, push the pin into each hole, and tell Claude the notch count of the tightest hole it slides into by hand",
        "needs_a_real_print_to_confirm": "everything: the slicer cannot show fit",
    }
    image = render.render(model, ["iso", "top"])
    return _preview("make_fit_test", [], [("fit-test", model)], "Create the fit test coupon?", report, image)


def main() -> None:
    server.run("stdio")


if __name__ == "__main__":
    main()
