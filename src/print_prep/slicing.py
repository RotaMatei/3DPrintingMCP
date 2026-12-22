"""Write 3MF projects, slice them with OrcaSlicer and read time and grams."""

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np

from . import store
from .check import bed_angle
from .orca import OrcaError, find_orca
from .printer import profiles, rules
from .profiles import write_preset
from .plate import is_plate, pieces
from .store import Model, UserError

CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PACKAGE = "http://schemas.openxmlformats.org/package/2006"
TYPES = (
    f'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="{PACKAGE}/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>'
)
RELS = (
    f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PACKAGE}/relationships"><Relationship Target="/3D/3dmodel.model" '
    'Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
)

# One per slot: without distinct colours OrcaSlicer takes two slots of the same preset for one filament and drops the prime tower.
COLOURS = [f"#{r:02X}{g:02X}{b:02X}" for b in (0x40, 0xC0) for g in (0x30, 0x90, 0xE0) for r in (0xF0, 0x90, 0x30)][:16]


@dataclass
class Sliced:
    """One finished slice."""

    seconds: float
    grams: float
    support: float
    brim: float  # with the skirt
    has_brim: bool
    waste: float
    start_purge: float
    filaments: list[dict]
    filament_changes: int
    slicer: str
    project: Path  # the 3MF OrcaSlicer exported, G-code included

    def as_dict(self) -> dict:
        model = self.grams - self.support - self.brim - self.waste - self.start_purge
        return {
            "time": f"{int(self.seconds // 3600)} h {int(self.seconds % 3600 // 60)} min",
            "time_s": round(self.seconds),
            "total_g": round(self.grams, 2),
            "model_g": round(model, 2),
            "supports_g": round(self.support, 2),
            "brim_g": round(self.brim, 2),
            "filament_change_waste_g": round(self.waste, 2),
            "start_purge_g": round(self.start_purge, 2),
            "filament_changes": self.filament_changes,
            "filaments": self.filaments,
        }


def _mesh_xml(number: int, mesh) -> str:
    vertices = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in mesh.vertices.tolist())
    faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in mesh.faces.tolist())
    return f'<object id="{number}" type="model"><mesh><vertices>{vertices}</vertices><triangles>{faces}</triangles></mesh></object>'


def _write_project(model: Model, printer: dict, path: Path) -> None:
    """A 3MF with one object per model, placed on the bed. Parts carry their filament slot, objects on a plate their settings."""
    limits, objects, items, configs, number = rules(printer), "", "", "", 1
    for piece in pieces(model):
        place = _placement(piece, limits, printer)
        inner = range(number, number + len(piece.parts))
        top, number = inner.stop, inner.stop + 1
        objects += "".join(_mesh_xml(i, p.mesh) for i, p in zip(inner, piece.parts))
        components = "".join(f'<component objectid="{i}"/>' for i in inner)
        objects += f'<object id="{top}" type="model"><components>{components}</components></object>'
        items += f'<item objectid="{top}" transform="{place}" printable="1"/>'
        own = piece.settings if is_plate(model) else {}
        configs += (
            f'<object id="{top}"><metadata key="name" value={quoteattr(piece.model_id)}/><metadata key="extruder" value="{piece.parts[0].slot}"/>'
            + "".join(f"<metadata key={quoteattr(k)} value={quoteattr(v)}/>" for k, v in own.items())
            + "".join(f'<part id="{i}" subtype="normal_part"><metadata key="name" value={quoteattr(p.name)}/><metadata key="extruder" value="{p.slot}"/></part>' for i, p in zip(inner, piece.parts))
            + "</object>"
        )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr(
            "3D/3dmodel.model",
            f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" xmlns="{CORE}">'
            f'<metadata name="Application">OrcaSlicer-2.5.0</metadata><resources>{objects}</resources><build>{items}</build></model>',
        )
        z.writestr("Metadata/model_settings.config", f'<?xml version="1.0" encoding="UTF-8"?><config>{configs}</config>')


def _placement(model: Model, limits, printer: dict) -> str:
    """3MF transform that centres a model on the bed, turned so that it fits."""
    whole = model.merged()
    angle = bed_angle(whole, limits)
    if angle is None or whole.extents[2] > limits.height:
        raise UserError(f"The model ({' x '.join(f'{v:.0f}' for v in whole.extents)} mm) does not fit the build volume of {printer['model']}.")
    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    turned = whole.vertices[:, :2] @ np.array([[c, s], [-s, c]])
    bed = np.array(limits.bed)
    shift = (bed.min(0) + bed.max(0)) / 2 - (turned.min(0) + turned.max(0)) / 2
    return f"{c:.9f} {s:.9f} 0 {-s:.9f} {c:.9f} 0 0 0 1 {shift[0]:.6f} {shift[1]:.6f} {-whole.bounds[0, 2]:.6f}"


def filament_presets(model: Model, printer: dict) -> list[str]:
    """Preset of every slot up to the highest one used."""
    return [model.materials.get(s, printer["filament"]) for s in range(1, max(p.slot for p in model.parts) + 1)]


def colours(model: Model, count: int) -> list[str]:
    chosen = model.notes.get("colours", {})
    return [chosen.get(str(i + 1), c) for i, c in enumerate(COLOURS[:count])]


def _key(model: Model, printer: dict, presets: list[dict]) -> str:
    digest = hashlib.sha256(str(find_orca()).encode() + str(find_orca().stat().st_mtime_ns).encode())
    about = [printer["model"], presets, [(p.name, p.slot) for p in model.parts], *([model.notes["plate"]] if is_plate(model) else []), *([model.notes["colours"]] if "colours" in model.notes else [])]
    digest.update(json.dumps(about, sort_keys=True).encode())
    for p in model.parts:
        digest.update(np.asarray(p.mesh.vertices, float).tobytes() + np.asarray(p.mesh.faces, np.int64).tobytes())
    return digest.hexdigest()[:32]


def _record_changes(project: Path, changed: list[str]) -> None:
    """Tell OrcaSlicer which print settings differ from the system preset, so opening the file keeps them."""
    name, fresh = "Metadata/project_settings.config", project.with_suffix(".new")
    with zipfile.ZipFile(project) as old, zipfile.ZipFile(fresh, "w", zipfile.ZIP_DEFLATED) as new:
        for info in old.infolist():
            data = old.read(info)
            if info.filename == name:
                config = json.loads(data)
                columns = config.get("different_settings_to_system") or [""] * (len(config["filament_settings_id"]) + 2)
                columns[0] = ";".join(sorted({*filter(None, columns[0].split(";")), *changed}))  # OrcaSlicer may have listed its own
                config["different_settings_to_system"] = columns
                data = json.dumps(config, indent=4).encode()
            new.writestr(info, data)
    os.replace(fresh, project)


def _run(command: list[str], folder: Path, timeout: float, retry: bool = True) -> None:
    try:
        done = subprocess.run(command, cwd=folder, capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as error:
        raise OrcaError(f"OrcaSlicer did not finish within {timeout:.0f} s.") from error
    except OSError as error:  # Windows sometimes fails to start a Store app while others are starting
        if not retry:
            raise OrcaError(f"OrcaSlicer could not be started: {error}") from error
        time.sleep(2)
        return _run(command, folder, timeout, retry=False)
    if done.returncode or not (folder / "plate_1.statistics.json").is_file():
        reason = ""
        if (folder / "result.json").is_file():
            reason = json.loads((folder / "result.json").read_text(encoding="utf-8", errors="replace")).get("error_string", "")
        log = "".join(p.read_text(encoding="utf-8", errors="replace") for p in folder.glob("*.log"))
        if "between WipeTower and" in log or "Prime tower is partially outside" in log + done.stderr + reason:
            # shortcut: the model stays centred, so parts up to about 40 mm smaller than the bed are refused; push the model aside if that matters
            raise OrcaError("There is no room on the bed for the prime tower next to this model. Use one filament, or print the parts separately and join them.")
        logged = log.partition("found slicing warnings: ")[2].strip()
        text = (done.stderr.strip() or reason or logged or f"exit code {done.returncode}")[:600]
        raise OrcaError(f"OrcaSlicer refused to slice this: {text}")


def slice_model(model: Model, printer: dict, settings: dict[str, str] | None = None, timeout: float = 300) -> Sliced:
    """Slice with the printer's own profile plus `settings`. Identical jobs are read from the cache."""
    find, vendor = profiles(), printer["vendor"]
    settings = settings or {}
    machine = find.resolve(vendor, "machine", printer["machine"])
    system = find.resolve(vendor, "process", printer["process"])
    names = filament_presets(model, printer)
    filaments = [find.resolve(vendor, "filament", n) for n in names]
    process = system | settings
    cache = store.home() / "slices"
    cache.mkdir(exist_ok=True)
    folder = cache / _key(model, printer, [machine, process, *filaments])
    if not folder.is_dir():
        work = Path(tempfile.mkdtemp(prefix="job-", dir=cache))
        try:
            _write_project(model, printer, work / "in.3mf")
            files = [write_preset(machine, "machine", printer["machine"], work / "machine.json"), write_preset(process, "process", printer["process"], work / "process.json")]
            loads = [write_preset(f, "filament", n, work / f"filament{i}.json") for i, (f, n) in enumerate(zip(filaments, names))]
            _run(
                [str(find_orca()), "--debug", "2", "--filament-colour", ";".join(colours(model, len(names))), "--datadir", str(work / "data"), "--load-settings", ";".join(map(str, files)), "--load-filaments", ";".join(map(str, loads)),
                 *(["--arrange", "1"] if is_plate(model) or len({p.slot for p in model.parts}) > 1 else []), "--slice", "0", "--export-statistics", "--export-3mf", "project.3mf", "--outputdir", str(work), str(work / "in.3mf")],
                work, timeout,
            )  # fmt: skip
            if (plates := len(list(work.glob("plate_*.statistics.json")))) > 1:  # OrcaSlicer moves what does not fit to further plates
                raise OrcaError(f"These models do not fit on one plate of {printer['model']}; they need {plates}. Put fewer on each plate.")
            _record_changes(work / "project.3mf", [k for k, v in settings.items() if system.get(k) != v])
            done = Path(tempfile.mkdtemp(prefix="done-", dir=cache))
            for name in ("project.3mf", "plate_1.statistics.json"):
                shutil.move(work / name, done / name)
            try:
                done.rename(folder)
            except OSError:  # another run finished the same job first
                shutil.rmtree(done, ignore_errors=True)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return _read(folder, model, names)


def _read(folder: Path, model: Model, names: list[str]) -> Sliced:
    stats = json.loads((folder / "plate_1.statistics.json").read_text(encoding="utf-8"))
    total, features = stats["summary"], stats["summary"]["features"]
    brim = sum(features.get(k, {}).get("weight", 0) for k in ("Brim", "Skirt"))
    filaments = []
    for f in total["filaments"]:
        filaments.append(
            {
                "slot": f["id"],
                "filament": names[f["id"] - 1],
                "total_g": round(f["weight"], 2),
                "model_g": round(f["model"]["weight"], 2),
                "supports_g": round(f["support"]["weight"], 2),
                "filament_change_waste_g": round(f["prime_tower"]["weight"] + f["flush"]["weight"], 2),
            }
        )
    if brim:  # OrcaSlicer counts brim as model; it is printed with whatever touches the bed
        low = min(p.mesh.bounds[0, 2] for p in model.parts)
        slots = {p.slot for p in model.parts if p.mesh.bounds[0, 2] < low + 0.05}
        for f in filaments:
            if slots == {f["slot"]}:
                f["brim_g"], f["model_g"] = round(brim, 2), round(f["model_g"] - brim, 2)
            elif f["slot"] in slots:
                f["note"] = "model_g includes this filament's share of the brim"
    return Sliced(
        seconds=total["time"],
        grams=total["weight"],
        support=sum(f["support"]["weight"] for f in total["filaments"]),
        brim=brim,
        has_brim="Brim" in features,
        waste=sum(f["prime_tower"]["weight"] + f["flush"]["weight"] for f in total["filaments"]),
        start_purge=features.get("Custom", {}).get("weight", 0),
        filaments=filaments,
        filament_changes=total["filament_changes"],
        slicer=stats["generator"],
        project=folder / "project.3mf",
    )
