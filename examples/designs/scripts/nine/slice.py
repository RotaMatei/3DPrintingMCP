import asyncio,os,sys,json,time,pathlib
os.environ["PRINT_PREP_HOME"]="work/nine/home"
from mcp import Client
from print_prep.server import server
ids=json.load(open("work/nine/ids.json")); out=pathlib.Path("work/nine/files").resolve(); out.mkdir(exist_ok=True)
async def main():
    async with Client(server) as c:
        for n in sys.argv[1:]:
            t=time.time(); r=await c.call_tool("optimize_print",{"model_id":ids[n],"time_budget_s":100})
            if r.is_error: print("FAIL",n,r.content[0].text[:400]); continue
            g=r.structured_content; w=g["winner"]
            if not w: print("NO WINNER",n,json.dumps(g)[:900]); continue
            e=await c.call_tool("export_print",{"model_id":w["model_id"],"path":str(out/f"{n}.3mf"),"overwrite":True})
            s=await c.call_tool("export_step",{"model_id":ids[n],"path":str(out/f"{n}.step"),"overwrite":True})
            x=e.structured_content or {}
            print(n,"|",x.get("time"),x.get("total_g"),"g support",x.get("supports_g"),"brim",x.get("brim_g"),"|",w["orientation"],"|",e.is_error and e.content[0].text[:300],s.is_error,"|",round(time.time()-t),"s | remaining:",json.dumps(w.get("findings") or w.get("remaining") or "")[:300], [k for k in g], flush=True)
asyncio.run(main())
