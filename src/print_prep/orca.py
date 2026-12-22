"""Find OrcaSlicer and run it headless."""

import os
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from mcp.server.mcpserver.exceptions import ToolError


class OrcaError(ToolError):
    """OrcaSlicer is missing or refused a job."""


def _store_install() -> Path | None:
    """Folder of the Microsoft Store package, which is not on any fixed path."""
    if sys.platform != "win32":
        return None
    cmd = ["powershell", "-NoProfile", "-Command", "(Get-AppxPackage *OrcaSlicer*).InstallLocation"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(out.splitlines()[0]) / "orca-slicer.exe" if out else None


@lru_cache(maxsize=1)
def find_orca() -> Path:
    """Path of the OrcaSlicer executable. Set ORCA_SLICER to override."""
    override = os.environ.get("ORCA_SLICER")
    if override:
        if not Path(override).is_file():
            raise OrcaError(f"ORCA_SLICER points to {override}, which is not a file")
        return Path(override)
    guesses = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "OrcaSlicer/orca-slicer.exe",
        Path("/Applications/OrcaSlicer.app/Contents/MacOS/OrcaSlicer"),
    ]
    on_path = shutil.which("orca-slicer")
    if on_path and "WindowsApps" not in on_path:  # the Store alias hides the resources folder
        guesses.append(Path(on_path).resolve())
    for path in guesses:
        if path.is_file():
            return path
    store = _store_install()
    if store and store.is_file():
        return store
    raise OrcaError("OrcaSlicer was not found. Install version 2.5 or later from https://orcaslicer.com, or set ORCA_SLICER to its executable.")


def profiles_dir() -> Path:
    """Folder holding the bundled vendor profiles."""
    exe = find_orca()
    for folder in (exe.parent / "resources/profiles", exe.parent.parent / "Resources/profiles", exe.parent.parent / "resources/profiles"):
        if folder.is_dir():
            return folder
    raise OrcaError(f"no profiles folder found next to {exe}")
