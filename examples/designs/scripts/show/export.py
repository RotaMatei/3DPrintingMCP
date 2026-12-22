import asyncio,os,json,pathlib,zipfile
os.environ["PRINT_PREP_HOME"]="work/show/home"
from mcp import Client
from print_prep.server import server
out=pathlib.Path("work/show/files").resolve(); out.mkdir(exist_ok=True)
win=lambda n:json.load(open(f"work/show/{n}.json"))["winner"]["model_id"]
async def main():
    async with Client(server) as c:
        pair=await c.call_tool("arrange_plate",{"model_ids":[win("turbo-left"),win("turbo-right")]}); assert not pair.is_error,pair.content[0].text
        jobs={"cathedral":win("cathedral"),"vortex":win("vortex"),"orbital-habitat":win("orbital-habitat"),"v12-engine-gearbox":win("v12-engine"),"twin-turbos":pair.structured_content["model_id"],"radiator-fan":win("radiator")}
        for n,m in jobs.items():
            r=await c.call_tool("export_print",{"model_id":m,"path":str(out/f"{n}.3mf"),"overwrite":True},read_timeout_seconds=400)
            if r.is_error: print("FAIL",n,r.content[0].text[:500]); continue
            g=r.structured_content; cfg=json.loads(zipfile.ZipFile(out/f"{n}.3mf").read("Metadata/project_settings.config"))
            print(n,g["time"],g["total_g"],"| model",g["model_g"],"sup",g["supports_g"],"waste",g["filament_change_waste_g"],"changes",g["filament_changes"]); [print("    ",q["filament"].split(" @")[0],cfg["filament_colour"][q["slot"]-1],q["total_g"],"g, waste",q["filament_change_waste_g"]) for q in g["filaments"]]
        for n in("cathedral","vortex","orbital-habitat","v12-engine","turbo-left","turbo-right","radiator"):
            r=await c.call_tool("export_step",{"model_id":json.load(open(f"work/show/{n}.id")),"path":str(out/f"{n}.step"),"overwrite":True},read_timeout_seconds=400)
            if r.is_error: print("FAIL step",n,r.content[0].text[:300])
asyncio.run(main())
