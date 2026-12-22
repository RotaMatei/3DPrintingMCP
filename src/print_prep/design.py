"""Parts described as named measurements and a list of features. No scripts: every value is a number or simple arithmetic."""

import ast
import json
import math
import operator
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
import trimesh
from pydantic import BaseModel, ConfigDict, Field

from . import geometry, store
from .check import LIMITS
from .store import Model, Part, UserError

Num = Annotated[float | str, Field(description='mm, or arithmetic with parameter names such as "width/2 - wall"')]
Point = Annotated[list[Num], Field(min_length=3, max_length=3)]
Side = Literal["+x", "-x", "+y", "-y", "+z", "-z"]
LARGEST = 2000.0
TIMEOUT = 240
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
FUNCTIONS = {
    "min": min, "max": max, "abs": abs, "sqrt": math.sqrt,
    "sin": lambda d: math.sin(math.radians(d)), "cos": lambda d: math.cos(math.radians(d)), "tan": lambda d: math.tan(math.radians(d)),
}  # fmt: skip


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Parameter(Strict):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    value: Num
    source: Literal["user", "assumed", "derived"] = Field(description="user: they said it. assumed: you chose it. derived: follows from others")
    why: str = Field("", max_length=200, description="Reason for an assumed value")


class Feature(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    part: str = Field("main", pattern=r"^[a-z][a-z0-9_-]{0,39}$", description="Give features that get their own filament or colour another part name")


class Placed(Feature):
    at: Point | Annotated[list[Point], Field(min_length=1, max_length=200)] = Field([0.0, 0.0, 0.0], description="[x, y, z], or a list of points to repeat it")


class Body(Placed):
    cut: bool = Field(False, description="Remove this shape instead of adding it")
    rotate: Point = Field([0.0, 0.0, 0.0], description="Degrees about x, y, z, around `at`")


class BoxShape(Body):
    """Centred on x and y, standing on z."""

    type: Literal["box"]
    size: Point
    corner_radius: Num = Field(0.0, description="Rounds the four upright edges")


class CylinderShape(Body):
    """Starts at `at` and runs along direction."""

    type: Literal["cylinder"]
    diameter: Num
    height: Num
    top_diameter: Num | None = Field(None, description="For a cone")
    direction: Side = "+z"


class ExtrudeShape(Body):
    """A closed outline pulled along the axis its plane lacks, in the positive direction."""

    type: Literal["extrude"]
    plane: Literal["xy", "xz", "yz"] = "xy"
    points: list[Annotated[list[Num], Field(min_length=2, max_length=2)]] = Field(min_length=3, max_length=200)
    height: Num


class RevolveShape(Body):
    """An outline of [radius, z] points turned around the z axis."""

    type: Literal["revolve"]
    points: list[Annotated[list[Num], Field(min_length=2, max_length=2)]] = Field(min_length=3, max_length=200)
    angle: Num = 360.0


class Counterbore(Strict):
    diameter: Num
    depth: Num


class Countersink(Strict):
    diameter: Num
    angle: Num = 90.0


class HoleShape(Placed):
    """`at` is the middle of the opening, on the surface."""

    type: Literal["hole"]
    diameter: Num
    depth: Num = Field(0.0, description="0 goes all the way through")
    direction: Side = Field("-z", description="The way the drill moves")
    counterbore: Counterbore | None = None
    countersink: Countersink | None = None


class EdgeChange(Feature):
    """Rounds or bevels edges of everything built so far. Without parallel_to, side or near: all edges."""

    type: Literal["round", "chamfer"]
    size: Num
    parallel_to: Literal["", "x", "y", "z"] = ""
    side: Literal["", "+x", "-x", "+y", "-y", "+z", "-z"] = Field("", description="Only edges on the outermost face on this side")
    near: list[Point] = Field([], max_length=50, description="Only the edge closest to each point")


class Shell(Feature):
    """Hollows everything built so far, leaving walls of this thickness inside the outer shape."""

    type: Literal["shell"]
    thickness: Num
    open: list[Side] = Field([], description="Sides without a wall")


AnyFeature = Annotated[
    BoxShape | CylinderShape | ExtrudeShape | RevolveShape | HoleShape | EdgeChange | Shell,
    Field(discriminator="type"),
]
LENGTHS = ("diameter", "height", "size", "thickness")  # must be above zero


def _compute(text: str, lookup) -> float:
    def value(node: ast.AST) -> float:
        match node:
            case ast.Expression(body=body):
                return value(body)
            case ast.Constant(value=v) if type(v) in (int, float):
                return float(v)
            case ast.Name(id=name):
                return lookup(name)
            case ast.UnaryOp(op=ast.USub(), operand=x):
                return -value(x)
            case ast.BinOp(left=a, op=op, right=b) if type(op) in OPERATORS:
                return OPERATORS[type(op)](value(a), value(b))
            case ast.Call(func=ast.Name(id=name), args=args, keywords=[]) if name in FUNCTIONS and args:
                return FUNCTIONS[name](*map(value, args))
        raise UserError(f"{text!r} may only use numbers, parameter names, + - * / ( ) and {', '.join(FUNCTIONS)}.")

    if len(text) > 200:
        raise UserError("An expression may have at most 200 characters.")
    try:
        return value(ast.parse(text.strip(), mode="eval"))
    except (SyntaxError, TypeError, ValueError, ArithmeticError, RecursionError) as error:
        raise UserError(f"{text!r} cannot be calculated: {error}") from error


def resolve(parameters: list[dict]) -> dict[str, float]:
    """Numbers for all parameters, which may refer to each other in any order."""
    raw, done, open_ = {}, {}, []
    for p in parameters:
        if p["name"] in raw or p["name"] in FUNCTIONS:
            raise UserError(f"The parameter name {p['name']!r} is taken.")
        raw[p["name"]] = p["value"]

    def get(name: str) -> float:
        if name not in raw:
            raise UserError(f"Unknown parameter {name!r}. Known: {', '.join(raw)}.")
        if name in open_:
            raise UserError(f"The parameters {' -> '.join([*open_, name])} depend on each other in a circle.")
        if name not in done:
            open_.append(name)
            done[name] = _number(raw[name], get)
            open_.pop()
        return done[name]

    for name in raw:
        get(name)
    return done


def _number(value: float | str, lookup) -> float:
    number = _compute(value, lookup) if isinstance(value, str) else float(value)
    if not math.isfinite(number) or abs(number) > LARGEST:
        raise UserError(f"{value!r} gives {number:g}, outside the limit of {LARGEST:g} mm.")
    return round(number, 6)


def _numbers(features: list[dict], known: dict[str, float]) -> list[dict]:
    """The features with every expression replaced by its number."""

    def lookup(name: str) -> float:
        if name not in known:
            raise UserError(f"Unknown parameter {name!r}. Known: {', '.join(known)}.")
        return known[name]

    texts = ("id", "part", "type", "direction", "plane", "side", "parallel_to", "open", "cut")

    def walk(key: str, value: Any) -> Any:
        if value is None or key in texts:
            return value
        if isinstance(value, dict):
            return {k: walk(k, v) for k, v in value.items()}
        if isinstance(value, list):
            return [walk("", v) for v in value]
        return _number(value, lookup)

    out = []
    for f in features:
        try:
            new = walk("", f)
        except UserError as error:
            raise UserError(f"Feature {f['id']!r}: {error}") from error
        sizes = [new.get(k) for k in LENGTHS] + [(new.get("counterbore") or {}).get("depth"), (new.get("countersink") or {}).get("diameter")]
        for size in sizes:
            for v in size if isinstance(size, list) else [size]:
                if v is not None and v <= 0:
                    raise UserError(f"Feature {f['id']!r}: a size is {v:g} mm. Sizes must be above zero.")
        if "at" in new and not isinstance(new["at"][0], list):
            new["at"] = [new["at"]]
        out.append(new)
    return out


def _touching(mesh: trimesh.Trimesh) -> str:
    """Where faces of a mesh meet along an edge that more or fewer than two of them share."""
    edges, uses = np.unique(mesh.edges_sorted, axis=0, return_counts=True)
    places = np.unique(mesh.vertices[edges[uses != 2]].mean(axis=1).round(1), axis=0)
    return f", near {', '.join(str(p.tolist()) for p in places[:: max(1, len(places) // 6)][:6])}" if len(places) else ""


def _run(spec: dict, step: bool) -> tuple[list[Part], dict, bytes | None]:
    """Build in a process of its own: impossible shapes can crash or stall a CAD kernel."""
    features = _numbers(spec["features"], resolve(spec["parameters"]))
    with tempfile.TemporaryDirectory() as folder:
        job, result = Path(folder, "job.json"), Path(folder, "result.json")
        job.write_text(json.dumps({"name": spec["name"], "features": features, "step": step}), encoding="utf-8")
        try:
            subprocess.run([sys.executable, "-I", "-m", "print_prep.cad", str(job), folder], capture_output=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as error:
            raise UserError(f"Building took longer than {TIMEOUT} seconds. Use fewer features or fewer rounded edges.") from error
        if not result.is_file():
            raise UserError("The CAD kernel crashed on this shape. Leave out the last rounded or hollowed feature and try again.")
        report = json.loads(result.read_text(encoding="utf-8"))
        if "error" in report:
            raise UserError(report["error"])
        with np.load(Path(folder, "mesh.npz"), allow_pickle=False) as data:
            parts = [Part(name, trimesh.Trimesh(data[f"v{i}"], data[f"f{i}"], process=True)) for i, name in enumerate(report["parts"])]
        for part in parts:
            a, b, c = part.mesh.faces.T
            part.mesh.update_faces((a != b) & (b != c) & (a != c))  # pointed tips leave a triangle with two equal corners
            if not geometry.is_solid(part.mesh):
                raise UserError(f"The part {part.name!r} has touching edges or points, so it is not a closed solid. Let the features overlap a little{_touching(part.mesh)}.")
        return parts, report, Path(folder, "part.step").read_bytes() if step else None


def build(name: str, parameters: list[dict], features: list[dict], printer: dict | None, parent: str | None = None) -> tuple[Model, dict]:
    """Build and store a part. Its description is kept with it, so that a measurement can be changed later."""
    ids = [f["id"] for f in features]
    if len(set(ids)) < len(ids):
        raise UserError("Every feature needs its own id.")
    if not any(p["name"] == "clearance" for p in parameters):
        measured = (printer or {}).get("clearance_mm")
        why = "measured with make_fit_test on this printer" if measured else "default gap per side for parts that fit together, not measured on this printer"
        parameters = [*parameters, {"name": "clearance", "value": measured or LIMITS["clearance_mm"]["value"], "source": "derived" if measured else "assumed", "why": why}]
    spec = {"name": name, "parameters": parameters, "features": features}
    parts, report, _ = _run(spec, False)
    if len(parts) == 1:
        parts[0].name = name
    model = store.save(Model(parts, parent, "design_part", notes={"design": spec}), name)
    used = json.dumps([features, [p["value"] for p in parameters]])
    values = {k: v for k, v in resolve(parameters).items() if k != "clearance" or "clearance" in used}
    return model, {
        "model_id": model.model_id,
        "size_mm": geometry._r(model.merged().extents),
        **({"parts": report["parts"]} if len(parts) > 1 else {}),
        "volume_mm3": round(report["volume"], 2),
        "parameters": values,
        "assumed_tell_the_user": {p["name"]: f"{values[p['name']]:g} mm. {p['why']}".strip() for p in parameters if p["source"] == "assumed" and p["name"] in values},
        "volume_change_by_feature_mm3": report["changes"],
    }


def of(model: Model) -> dict:
    """The description a model was built from, if its shape is still that one."""
    at = model
    while at.operation == "optimize_print" and at.parent:  # only turns the part
        at = store.get(at.parent)
    if at.operation != "design_part":
        designed = at
        while designed.parent and designed.operation != "design_part":
            designed = store.get(designed.parent)
        if designed.operation == "design_part":
            raise UserError(f"{model.model_id} was changed by {at.operation} after it was designed. Change {designed.model_id} instead and repeat that step.")
        raise UserError(f"{model.model_id} was not made with design_part, so it has no measurements to change. Use edit_model for small changes.")
    return at.notes["design"]


def revise(model: Model, parameters: list[dict], features: list[dict], remove: list[str], printer: dict | None) -> tuple[Model, dict]:
    old = of(model)
    values = {p["name"]: p for p in old["parameters"]} | {p["name"]: p for p in parameters}
    parts = {f["id"]: f for f in old["features"]} | {f["id"]: f for f in features}
    if unknown := [i for i in remove if i not in parts]:
        raise UserError(f"No feature {', '.join(unknown)}. The part has: {', '.join(parts)}.")
    new, report = build(old["name"], list(values.values()), [f for i, f in parts.items() if i not in remove], printer, model.model_id)
    return new, report | {"made_from": model.model_id}


def step(model: Model) -> bytes:
    return _run(of(model), True)[2]
