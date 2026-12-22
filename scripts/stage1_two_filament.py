"""Stage 1 proof: a 3MF with two bodies on two filaments that OrcaSlicer slices."""

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import trimesh

from print_prep.profiles import Profiles, write_preset

ORCA, out = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
out.mkdir(parents=True, exist_ok=True)
a = trimesh.creation.box((20, 20, 10)); a.apply_translation((0, 0, 5))
b = trimesh.creation.box((20, 20, 10)); b.apply_translation((0, 0, 15))


def mesh_xml(i, m):
    v = "".join(f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>' for x, y, z in m.vertices)
    t = "".join(f'<triangle v1="{p}" v2="{q}" v3="{r}"/>' for p, q, r in m.faces)
    return f'<object id="{i}" type="model"><mesh><vertices>{v}</vertices><triangles>{t}</triangles></mesh></object>'


NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
model = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="en-US" xmlns="{NS}">'
         '<metadata name="Application">OrcaSlicer-2.5.4</metadata><resources>' + mesh_xml(1, a) + mesh_xml(2, b)
         + '<object id="3" type="model"><components><component objectid="1"/><component objectid="2"/></components></object>'
         '</resources><build><item objectid="3" transform="1 0 0 0 1 0 0 0 1 128 128 0" printable="1"/></build></model>')
parts = "".join(f'<part id="{i}" subtype="normal_part"><metadata key="name" value="p{i}"/><metadata key="extruder" value="{i}"/></part>' for i in (1, 2))
settings = f'<?xml version="1.0" encoding="UTF-8"?><config><object id="3"><metadata key="name" value="two"/><metadata key="extruder" value="1"/>{parts}</object></config>'
with zipfile.ZipFile(out / "in.3mf", "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
    z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    z.writestr("3D/3dmodel.model", model)
    z.writestr("Metadata/model_settings.config", settings)
p = Profiles(ORCA.parent / "resources/profiles")
machine = "Bambu Lab A1 0.4 nozzle"
m = p.resolve("BBL", "machine", machine)
write_preset(m, "machine", machine, out / "machine.json")
write_preset(p.resolve("BBL", "process", m["default_print_profile"]), "process", m["default_print_profile"], out / "process.json")
fils = sys.argv[3:5]
for i, f in enumerate(fils):
    write_preset(p.resolve("BBL", "filament", f), "filament", f, out / f"f{i}.json")


def orca(src, name, *extra):
    r = subprocess.run([str(ORCA), "--datadir", str(out / "data"), *extra, "--slice", "0", "--export-statistics",
                        "--export-3mf", name, "--outputdir", str(out), str(src)], capture_output=True, text=True, timeout=100)
    print(name, "rc", r.returncode, r.stderr[-800:])
    if (out / "result.json").exists(): print((out / "result.json").read_text()[:600])
    s = json.loads((out / "plate_1.statistics.json").read_text())["summary"]
    print({k: s[k] for k in ("time", "weight", "filament_changes")})
    for f in s["filaments"]:
        print(f["id"], {k: f[k]["weight"] for k in ("model", "support", "prime_tower", "flush")})


orca(out / "in.3mf", "out.3mf", "--load-settings", f"{out / 'machine.json'};{out / 'process.json'}", "--load-filaments", f"{out / 'f0.json'};{out / 'f1.json'}")
(out / "plate_1.statistics.json").unlink()
orca(out / "out.3mf", "again.3mf")  # the exported project re-opens with its own settings
