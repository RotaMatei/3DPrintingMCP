"""Match what the user says about their printer to an OrcaSlicer profile."""

import re
from functools import lru_cache

import numpy as np

from . import store
from .check import LIMITS, Rules
from .orca import profiles_dir
from .profiles import Profiles
from .store import UserError

LABELS = {"BBL": "Bambu Lab"}  # vendor files whose name is not the brand
MAX_SLOTS = 16


@lru_cache(maxsize=1)
def profiles() -> Profiles:
    return Profiles(profiles_dir())


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9+]", "", text.lower())


def brands() -> list[str]:
    return sorted((LABELS.get(v, v) for v in profiles().vendors()), key=str.lower)


def _vendor(brand: str) -> str | None:
    wanted = _norm(brand)
    hits = [v for v in profiles().vendors() if wanted in (_norm(v), _norm(LABELS.get(v, v)))]
    hits = hits or [v for v in profiles().vendors() if wanted and _norm(LABELS.get(v, v)).startswith(wanted)]
    return hits[0] if len(hits) == 1 else None


def models(vendor: str) -> list[str]:
    return sorted({m["name"] for m in profiles().vendor(vendor)["models"]})


def nozzles(vendor: str, model: str) -> list[str]:
    return sorted({n for m in profiles().vendor(vendor)["models"] if m["name"] == model for n in m["nozzles"]})


def _model(vendor: str, model: str) -> str | None:
    wanted, brand = _norm(model), _norm(LABELS.get(vendor, vendor))
    names = models(vendor)
    hits = [n for n in names if wanted in (_norm(n), _norm(n).removeprefix(brand), brand + _norm(n))]
    hits = hits or [n for n in names if wanted and wanted in _norm(n)]
    return hits[0] if len(hits) == 1 else None


def match(brand: str, model: str) -> tuple[str | None, str | None]:
    """Vendor and model named by the user; None for whatever is missing or ambiguous."""
    vendor = _vendor(brand) if brand else None
    if vendor is None and model and not brand:
        exact = [v for v in profiles().vendors() if any(_norm(model) in (_norm(n), _norm(LABELS.get(v, v)) + _norm(n)) for n in models(v))]
        vendor = exact[0] if len(exact) == 1 else None
    return vendor, _model(vendor, model) if vendor and model else None


def choose(vendor: str, model: str, nozzle: str, slots: int) -> dict:
    """Resolve and save the printer. Raises when no profile fits; never picks another one."""
    if nozzle not in nozzles(vendor, model):
        raise UserError(f"{model} has no {nozzle} mm nozzle profile. Available: {', '.join(nozzles(vendor, model))}")
    if not 1 <= slots <= MAX_SLOTS:
        raise UserError(f"filament_slots must be 1 to {MAX_SLOTS}")
    preset = next((m["preset"] for m in profiles().machines(vendor) if (m["model"], m["nozzle"]) == (model, nozzle)), None)
    if preset is None:
        raise UserError(f"OrcaSlicer lists {model} with a {nozzle} mm nozzle but ships no preset for it")
    config = profiles().resolve(vendor, "machine", preset)
    processes = profiles().compatible(vendor, "process", preset)
    process = config.get("default_print_profile", "")
    if process not in processes:
        if not processes:
            raise UserError(f"No print profile is compatible with {preset}")
        process = processes[0]
    filament = (config.get("default_filament_profile") or [""])[0]
    filaments = profiles().compatible(vendor, "filament", preset)
    if filament not in filaments:
        filament = next((f for f in filaments if "PLA" in f), filaments[0] if filaments else filament)
    old = store.load_printer() or {}
    printer = {"vendor": vendor, "model": model, "nozzle": nozzle, "slots": slots, "machine": preset, "process": process, "filament": filament}
    if old.get("machine") == preset and "clearance_mm" in old:
        printer["clearance_mm"] = old["clearance_mm"]  # measured with make_fit_test on this printer
    store.save_printer(printer)
    return printer


def current() -> dict:
    printer = store.load_printer()
    if printer is None:
        raise UserError("No printer is set. Call set_printer first.")
    return printer


def _number(value, base: float, default: float) -> float:
    """A profile number that may be a percentage of `base`, or 0 for automatic."""
    text = value[0] if isinstance(value, list) else value
    if text in (None, "", "nil"):
        return default
    number = float(text[:-1]) / 100 * base if text.endswith("%") else float(text)
    return number or default


def rules(printer: dict | None, process: dict | None = None) -> Rules:
    """Printability limits of the active profile, or the labelled defaults without one."""
    if printer is None:
        return Rules()
    machine = profiles().resolve(printer["vendor"], "machine", printer["machine"])
    process = profiles().resolve(printer["vendor"], "process", printer["process"]) | (process or {})
    nozzle = float(machine["nozzle_diameter"][0])
    return Rules(
        line_width=_number(process.get("outer_wall_line_width"), nozzle, _number(process.get("line_width"), nozzle, nozzle)),
        layer_height=_number(process.get("layer_height"), 1, 0.2),
        overhang_deg=90 - _number(process.get("support_threshold_angle"), 1, 90 - LIMITS["overhang_angle_deg"]["value"]),
        bridge=_number(process.get("max_bridge_length"), 1, LIMITS["bridge_length_mm"]["value"]),
        bed=[tuple(map(float, p.split("x"))) for p in machine["printable_area"]],
        height=float(machine["printable_height"]),
        source=f"{printer['machine']} / {printer['process']}",
    )


def describe(printer: dict) -> dict:
    limits = rules(printer)
    return {
        "printer": printer["model"],
        "nozzle_mm": float(printer["nozzle"]),
        "filament_slots": printer["slots"],
        "bed_mm": np.ptp(np.array(limits.bed), axis=0).tolist(),
        "max_height_mm": limits.height,
        "machine_profile": printer["machine"],
        "print_profile": printer["process"],
        "default_filament": printer["filament"],
        "measured_clearance_mm": printer.get("clearance_mm"),
    }
