import os,json,numpy as np; os.environ["PRINT_PREP_HOME"]="work/show/home"
from print_prep import store,render,geometry
from print_prep.store import Model,Part
g=lambda n:store.get(json.load(open(f"work/show/{n}.painted")))
parts=[];sol={}
col={"1":"#1E1F22","2":"#A9B0B8","3":"#C8102E","4":"#C87533"}; slot={"black":1,"metal":2,"red":3,"copper":4}
for n in("v12-engine","turbo-left","turbo-right","radiator"):
    ps=[Part(p.name,p.mesh.copy(),slot[p.name]) for p in g(n).parts]
    if n=="radiator":   # stand it up in its seat, fan towards the engine
        for p in ps:
            v=p.mesh.vertices; p.mesh.vertices=np.column_stack([v[:,2]-82.0,v[:,0],v[:,1]]); 
        low=min(p.mesh.bounds[0,2] for p in ps)
        for p in ps: p.mesh.apply_translation([0,0,5-low])
    parts+=ps; sol[n]=geometry.union(Model(ps))
k=list(sol)
for i,a in enumerate(k):
    for b in k[:i]: print(a,b,"overlap mm3",round((sol[a]^sol[b]).volume(),2),"gap",round(sol[a].min_gap(sol[b],5),2), (sol[a]^sol[b]).bounding_box() if (sol[a]^sol[b]).volume()>.01 else "")
m=Model(parts,notes={"colours":col})
open("work/show/assembly.png","wb").write(render.render(m,[[-125,28],[-40,30],[-90,10],[-90,88]],show="materials",size=950))
print(m.merged().extents)
from PIL import Image,ImageDraw,ImageFont
f=ImageFont.load_default(34)
def pic(m,v,size):
    c=np.concatenate([np.tile(np.array(tuple(bytes.fromhex(m.notes["colours"][str(p.slot)][1:])),float),(len(p.mesh.faces),1)) for p in m.parts]); return render._draw(m.merged(),c,{},v,size,"",[])
a=Image.new("RGB",(2000,1000),"white"); a.paste(pic(m,[-125,28],1000),(0,0)); a.paste(pic(m,[-40,30],1000),(1000,0)); a.save("work/show/engine-assembled.png")
s=Image.new("RGB",(3*800,860),"white"); d=ImageDraw.Draw(s)
for i,(n,t,v) in enumerate((("cathedral","Most detailed: cathedral front",[-90,75]),("vortex","Most abstract: vortex",[-60,20]),("orbital-habitat","Most futuristic: orbital habitat",[-55,22]))):
    s.paste(pic(g(n),v,800),(800*i,60)); d.text((800*i+400,34),t,fill="black",font=f,anchor="mm")
s.save("work/show/showpieces.png")
