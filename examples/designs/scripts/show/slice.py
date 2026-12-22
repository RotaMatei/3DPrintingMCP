import asyncio,os,sys,json,time,pathlib
os.environ["PRINT_PREP_HOME"]="work/show/home"
from mcp import Client
from print_prep.server import server
out=pathlib.Path("work/show/files").resolve(); out.mkdir(exist_ok=True)
async def main():
    async with Client(server) as c:
        for n in sys.argv[1:]:
            t=time.time(); mid=json.load(open(f"work/show/{n}.painted"))
            r=await c.call_tool("optimize_print",{"model_id":mid,"intended_use":"decorative" if 0 else "","time_budget_s":560},read_timeout_seconds=900) 
            if r.is_error: print("FAIL",n,round(time.time()-t),r.content[0].text[:700],flush=True); continue
            g=r.structured_content; json.dump(g,open(f"work/show/{n}.json","w"),indent=1); w=g["winner"]
            print(n,round(time.time()-t),"s |",g["result"],"|",{k:w[k] for k in("model_id","orientation","supports","brim_mm","time","total_g","model_g","supports_g","filament_change_waste_g","filament_changes")},[(q["filament"],q["total_g"]) for q in w["filaments"]],"failing",[(q["code"],q["location"]) for q in g["still_failing"]][:4],"unfinished",g["not_finished_in_time"],flush=True)
asyncio.run(main())
