import asyncio,os,sys,json,io
os.environ["PRINT_PREP_HOME"]="work/show/home"
from mcp import Client
from print_prep.server import server
from print_prep import store,render
from PIL import Image
B="Bambu PLA "
def a(region,mat,slot,colour,**k): return dict(material=B+mat+" @BBL P2S" if 0 else B+mat,region=region,slot=slot,colour=colour,**k)
def band(z0,z1,mat,slot,colour): return dict(material=B+mat,box=[[-200,-200,z0],[200,200,z1]],slot=slot,colour=colour)
M={
"cathedral":([a("glass","Translucent",1,"#2F6BFF"),a("shadow","Matte",2,"#4A4F57"),a("stone","Marble",3,"#ECE7DC"),a("gold","Silk+",4,"#D9A520")],"",""),
"vortex":([band(35,75,"Silk+",2,"#8E2DA8"),band(75,115,"Matte",3,"#FF5A4F"),band(115,200,"Silk",4,"#FFC02E")],B+"Galaxy","#2B2A6B"),
"orbital-habitat":([a("deck","Galaxy",1,"#23304A"),a("hull","Matte",2,"#F2F3F5"),a("lights","Glow",3,"#7DFFB0"),a("accent","Metal",4,"#FF6A13")],"",""),
"v12-engine":([a("black","Matte",1,"#1E1F22"),a("metal","Metal",2,"#A9B0B8"),a("red","Silk+",3,"#C8102E"),a("copper","Silk",4,"#C87533")],"",""),
"turbo-left":([a("black","Matte",1,"#1E1F22"),a("copper","Silk",2,"#C87533"),a("metal","Metal",3,"#A9B0B8")],"",""),
"turbo-right":([a("black","Matte",1,"#1E1F22"),a("copper","Silk",2,"#C87533"),a("metal","Metal",3,"#A9B0B8")],"",""),
"radiator":([a("metal","Metal",1,"#A9B0B8"),a("black","Matte",2,"#1E1F22"),a("red","Silk+",3,"#C8102E"),a("copper","Silk",4,"#C87533")],"",""),
}
V={"cathedral":["top",[-70,35]],"vortex":[[-60,15],[20,50]],"orbital-habitat":[[-60,15],[-40,40]]}
async def main():
    async with Client(server) as c:
        for n in sys.argv[1:]:
            i,rest,rc=M[n]; mid=json.load(open(f"work/show/{n}.id"))
            r=await c.call_tool("assign_materials",{"model_id":mid,"assignments":i,"rest":rest,"rest_colour":rc})
            if r.is_error: print("FAIL",n,r.content[0].text[:500]); continue
            g=r.structured_content; json.dump(g["model_id"],open(f"work/show/{n}.painted","w")); m=store.get(g["model_id"])
            print(n,g["model_id"],m.materials,"warn",g["warnings"],"dv",g["volume_change_mm3"])
            open(f"work/show/{n}-c.png","wb").write(render.render(m,V.get(n,[[-60,30],[120,30]]),show="materials",size=900))
asyncio.run(main())
