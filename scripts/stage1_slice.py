"""Stage 1 proof: slice a 20 mm cube headless and read its time and grams."""

import json
import subprocess
import sys
import time
from pathlib import Path

import trimesh

from print_prep.profiles import Profiles, write_preset

ORCA = Path(sys.argv[1])
vendor, machine, out = sys.argv[2], sys.argv[3], Path(sys.argv[4]).resolve()
out.mkdir(parents=True, exist_ok=True)
cube = trimesh.creation.box((20, 20, 20))
cube.apply_translation((0, 0, 10))
cube.export(out / "cube.stl")
p = Profiles(ORCA.parent / "resources/profiles")
m = p.resolve(vendor, "machine", machine)
proc, fil = m["default_print_profile"], m["default_filament_profile"][0]
write_preset(m, "machine", machine, out / "machine.json")
write_preset(p.resolve(vendor, "process", proc), "process", proc, out / "process.json")
write_preset(p.resolve(vendor, "filament", fil), "filament", fil, out / "filament.json")
t = time.time()
r = subprocess.run(
    [str(ORCA), "--datadir", str(out / "data"), "--load-settings", f"{out / 'machine.json'};{out / 'process.json'}",
     "--load-filaments", str(out / "filament.json"), "--arrange", "1", "--ensure-on-bed", "--slice", "0",
     "--export-statistics", "--export-3mf", "out.3mf", "--outputdir", str(out), str(out / "cube.stl")],
    capture_output=True, text=True, timeout=110,
)
print(vendor, "rc", r.returncode, f"{time.time() - t:.1f}s", r.stdout[-1500:], r.stderr[-1500:])
print(sorted(f.name for f in out.iterdir()))
for f in out.glob("*.statistics.json"):
    s = json.loads(f.read_text())
    print(json.dumps({k: v for k, v in s.items() if k not in ("layers", "objects")}, indent=1)[:5000])
