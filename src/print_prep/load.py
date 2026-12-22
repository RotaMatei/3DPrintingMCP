"""Read model files, which may come from the internet, into the store."""

import io
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
import trimesh

from . import store
from .check import Rules, bed_angle
from .store import Model, Part, UserError

MAX_FILE = 200 * 2**20
MAX_UNPACKED = 2**30
MAX_FACES = 2_000_000
STEP = ("step", "stp")
# Chords stay within 0.01 mm and 0.2 rad of the true curve.
CONVERT = "import sys, cascadio; sys.exit(cascadio.step_to_glb(sys.argv[1], sys.argv[2], tol_linear=0.01, tol_angular=0.2))"
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "inch": 25.4}
UNITS_3MF = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "inch": 25.4, "foot": 304.8, "meter": 1000.0}


def _check_3mf(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNPACKED:
                raise UserError("The 3MF unpacks to more than 1 GB, so it was not opened.")
            for info in archive.infolist():
                if info.filename.endswith((".model", ".rels", ".xml")) and b"<!DOCTYPE" in archive.read(info)[:4096]:
                    raise UserError("The 3MF contains an XML document type declaration, so it was not opened.")
    except zipfile.BadZipFile as error:
        raise UserError("The file is not a valid 3MF.") from error


def _step_to_glb(data: bytes) -> bytes:
    """Triangles of a STEP file, in metres. In a process of its own, because a damaged file can crash the CAD library."""
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in.step"), Path(folder, "out.glb")
        source.write_bytes(data)
        try:
            done = subprocess.run([sys.executable, "-I", "-c", CONVERT, str(source), str(target)], capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as error:
            raise UserError("The STEP file took longer than 2 minutes to convert. Export it as STL from the CAD program instead.") from error
        if done.returncode or not target.is_file():
            raise UserError("The file could not be read as STEP.")
        if target.stat().st_size > MAX_UNPACKED:
            raise UserError("The STEP file turns into more than 1 GB of triangles, so it was not opened.")
        return target.read_bytes()


def read(path_text: str) -> tuple[Path, list[Part], float]:
    """Parts in the file and the scale to millimetres the file itself states."""
    path = Path(path_text).expanduser().resolve()
    kind = path.suffix.lower().lstrip(".")
    if kind not in ("stl", "obj", "3mf", *STEP):
        raise UserError("Only STL, OBJ, 3MF and STEP files can be loaded.")
    if not path.is_file():
        raise UserError(f"File not found: {path}")
    if path.stat().st_size > MAX_FILE:
        raise UserError(f"The file is larger than {MAX_FILE // 2**20} MB.")
    data = path.read_bytes()
    if kind == "3mf":
        _check_3mf(data)
    if kind in STEP:
        data, kind = _step_to_glb(data), "glb"
    try:  # no resolver: an OBJ must not pull in other files
        scene = trimesh.load_scene(io.BytesIO(data), file_type=kind, resolver=None, **({"skip_materials": True} if kind == "obj" else {}))
        meshes = [(name, scene.graph[name]) for name in scene.graph.nodes_geometry]
        parts = []
        for name, (matrix, key) in meshes:
            source = scene.geometry[key]
            if isinstance(source, trimesh.Trimesh) and len(source.faces):
                mesh = trimesh.Trimesh(source.vertices, source.faces, process=False)
                mesh.apply_transform(matrix)
                if kind == "glb":
                    mesh.apply_scale(1000)
                mesh.merge_vertices()
                parts.append(Part(str(key if kind == "3mf" or (kind == "glb" and "Open CASCADE" not in key) else path.stem)[:60], mesh))
    except Exception as error:  # parsers raise anything on malformed input
        raise UserError(f"The file could not be read as {kind.upper()}: {type(error).__name__}") from error
    if not parts:
        raise UserError("The file holds no triangles.")
    if sum(len(p.mesh.faces) for p in parts) > MAX_FACES:
        raise UserError(f"The model has more than {MAX_FACES:,} triangles. Simplify it first.")
    if not all(np.isfinite(p.mesh.vertices).all() for p in parts):
        raise UserError("The file holds invalid coordinates.")
    return path, parts, UNITS_3MF.get(scene.units or "", 1.0) if kind == "3mf" else 1.0


def place(parts: list[Part]) -> None:
    """Centre the parts together on x and y and stand them on z = 0."""
    low = np.min([p.mesh.bounds[0] for p in parts], axis=0)
    high = np.max([p.mesh.bounds[1] for p in parts], axis=0)
    for p in parts:
        p.mesh.apply_translation([*(-(low[:2] + high[:2]) / 2), -low[2]])


def _unit_doubts(size: np.ndarray, mesh: trimesh.Trimesh, rules: Rules) -> list[str]:
    largest, out = float(size.max()), []
    bed = float(np.ptp(np.array(rules.bed), axis=0).max()) if rules.bed else 256.0
    if largest < 1:
        out.append(f"Only {largest:.3g} mm across: the file may be in metres (1000x) or inches (25.4x).")
    elif largest < 10 and largest * 25.4 <= bed:
        out.append(f"Only {largest:.3g} mm across: if that is too small, the file may be in inches ({largest * 25.4:.0f} mm at 25.4x).")
    if largest > 1000:
        out.append(f"{largest:.0f} mm across: the file may be scaled up 1000x ({largest / 1000:.3g} mm) or 25.4x ({largest / 25.4:.0f} mm).")
    elif bed_angle(mesh, rules) is None or (rules.height and size[2] > rules.height):
        out.append(f"Larger than the printer's build volume. If the size is wrong, 25.4x too large would mean {largest / 25.4:.1f} mm; if it is right, split_model can cut it.")
    return out


def load(path_text: str, unit: str, rules: Rules) -> tuple[Model, dict]:
    path, parts, stated = read(path_text)
    if unit and unit not in UNITS:
        raise UserError(f"unit must be one of {', '.join(UNITS)}")
    scale = UNITS[unit] if unit else stated
    for p in parts:
        p.mesh.apply_scale(scale)
    place(parts)
    model = store.save(Model(parts, notes={"source": path.name}), path.stem)
    mesh = model.merged()
    return model, {
        "model_id": model.model_id,
        "size_mm": np.round(mesh.extents, 3).tolist(),
        "parts": [p.name for p in parts],
        "triangles": len(mesh.faces),
        "unit_used": unit or ("stated in the file" if path.suffix.lower() in (".3mf", ".step", ".stp") else "mm assumed: this format stores no unit"),
        "unit_warnings": _unit_doubts(mesh.extents, mesh, rules),
    }
