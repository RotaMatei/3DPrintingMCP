import asyncio,os,sys,json,time,base64,importlib
os.environ["PRINT_PREP_HOME"]="work/show/home"; sys.path.insert(0,"work/show")
from mcp import Client
from print_prep.server import server
D={}
for m in("objects","engine"):
    try: D|=importlib.import_module(m).D
    except ModuleNotFoundError: pass
async def one(c,name,sem):
    async with sem:
        p,fs=D[name]; t=time.time(); r=await c.call_tool("design_part",{"name":name,"parameters":p,"features":fs})
        if r.is_error: print("FAIL",name,len(fs),round(time.time()-t),"s",r.content[0].text[:900],flush=True); return
        g=r.structured_content; json.dump(g["model_id"],open(f"work/show/{name}.id","w")); open(f"work/show/{name}.png","wb").write(base64.b64decode(r.content[1].data))
        print(name,g["model_id"],g["size_mm"],"features",len(fs),"cm3",round(g["volume_mm3"]/1000,1),g.get("parts"),"thin:",[(x["code"],x["measured"],x["location"]) for x in g["too_thin_or_too_large_to_print"]][:6],round(time.time()-t),"s",flush=True)
async def main():
    async with Client(server) as c:
        s=asyncio.Semaphore(4); await asyncio.gather(*(one(c,n,s) for n in(sys.argv[1:] or D)))
asyncio.run(main())
