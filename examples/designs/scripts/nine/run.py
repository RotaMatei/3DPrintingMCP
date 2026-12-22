import asyncio,os,sys,json,time
os.environ["PRINT_PREP_HOME"]="work/nine/home"; sys.path.insert(0,"work/nine")
from designs import D
from mcp import Client
from print_prep.server import server
from print_prep import printer
printer.choose("BBL","Bambu Lab P2S","0.4",3)
import base64
async def one(c,name,sem,out):
    async with sem:
        p,fs=D[name]; r=await c.call_tool("design_part",{"name":name,"parameters":p,"features":fs})
        if r.is_error: print("FAIL",name,r.content[0].text[:500]); return
        g=r.structured_content; out[name]=g["model_id"]; open(f"work/nine/{name}.png","wb").write(base64.b64decode(r.content[1].data))
        print(name,g["model_id"],g["size_mm"],"features",len(fs),"thin/large:",[(x["code"],x["measured"]) for x in g["too_thin_or_too_large_to_print"]])
async def main():
    names=sys.argv[1:] or list(D); path="work/nine/ids.json"; out=json.load(open(path)) if os.path.exists(path) else {}
    async with Client(server) as c: await asyncio.gather(*(one(c,n,s,out) for s in [asyncio.Semaphore(4)] for n in names))
    json.dump(out,open(path,"w"))
t=time.time(); asyncio.run(main()); print(round(time.time()-t,1),"s")
