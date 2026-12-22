from lib import *
D={}
# ---------------- cathedral front, printed flat on its back -------------------
G,S,W="glass","shadow","stone"; Z1,Z2=1.6,3.2
def ar(id,part,w,h,xy,z0,z1,cut=False): return f(id,"extrude",part,points=arch(w,h),height=round(z1-z0,3),cut=cut,at=[R(x,y,z0) for x,y in xy])
def bx(id,part,sx,sy,xy,z0,z1,cut=False,**k): return f(id,"box",part,size=[sx,sy,round(z1-z0,3)],cut=cut,at=[R(x,y,z0) for x,y in xy],**k)
out=[[-70,0],[70,0],[70,138],[66,138],[52.6,186],[52.6,197],[47.4,197],[47.4,186],[34,138],[30,138],[30,112],[2.6,143],[2.6,150],[-2.6,150],[-2.6,143],[-30,112],[-30,138],[-34,138],[-47.4,186],[-47.4,197],[-52.6,197],[-52.6,186],[-66,138],[-70,138]]
both=lambda xs,y:[(s*x,y) for x in xs for s in(1,-1)]
F=[f("wall-dark","extrude",S,points=out,height=Z2-Z1,at=[0,0,Z1]), f("wall","extrude",W,points=out,height=1.8,at=[0,0,Z2])]
F+=[bx("courses",W,150,0.5,[(0,y) for y in range(4,138,4)],4.6,6,True),
    bx("joints",W,0.5,4,[(x+(3 if k%2 else 0),4*k+2) for k in range(14,34) for x in range(-69,70,8) if abs(x)>31 or k<27][:200],4.6,6,True)]
F+=[f("rose-open","cylinder",W,diameter=40,height=9,at=[0,88,Z1],cut=True), f("gable-rose-open","cylinder",W,diameter=13,height=9,at=[0,124,Z1],cut=True)]
# windows: a wide recess in the stone and a narrower opening through the dark layer
lanc=both([42.5,57.5],84); low=both([50],70)
F+=[ar("belfry-recess",W,11,30,lanc,Z2,9,True), ar("belfry-glass",W,8,31,[(x,y+1) for x,y in lanc],Z1,9,True),
    ar("spire-glass",W,4.5,7,both([50],146),Z1,9,True)]
F+=[bx("belfry-mullion-dark",S,1.1,37,[(x,y+19.5) for x,y in lanc],Z1,Z2), bx("belfry-mullion",W,1.1,37,[(x,y+19.5) for x,y in lanc],Z2,5.4),
    bx("belfry-bars-dark",S,9,1.1,[(x,y+k) for x,y in lanc for k in(8,16,24,32)],Z1,Z2), bx("belfry-bars",W,9,1.1,[(x,y+k) for x,y in lanc for k in(8,16,24,32)],Z2,4.4)]
# rose window
F+=[f("rose-rim","revolve",W,points=[[19,Z2],[23.5,Z2],[23.5,7.5],[22,9],[20.8,9],[19,7]],at=[0,88,0]), f("rose-rim-dark","revolve",S,points=tube(18.6,20.5,Z1,Z2),at=[0,88,0])]
for p,a,b,k in((S,Z1,Z2,"-dark"),(W,Z2,6,"")):
    F+=[f(f"rose-spokes{k}-{i}","box",p,size=[39.4,1.1,round(b-a,2)],at=[0,88,a],rotate=[0,0,i*30+15]) for i in range(6)]
    F+=[f("rose-mid"+k,"revolve",p,points=tube(11.2,12.4,a,b),at=[0,88,0]), f("rose-hub"+k,"revolve",p,points=tube(3.6,5,a,b),at=[0,88,0]),
        f("rose-eyes"+k,"revolve",p,points=tube(2.2,3.3,a,b),at=[[x,y,0] for x,y,_ in ring(12,15.6,0,0,(0,88))]),
        f("rose-buds"+k,"revolve",p,points=tube(1.0,2.0,a,b),at=[[x,y,0] for x,y,_ in ring(12,8.3,0,0,(0,88))])]
    F+=[f("gable-rim"+k,"revolve",p,points=tube(5.8,8,a,b+1 if p==W else b),at=[0,124,0])]+[f(f"gable-spokes{k}-{i}","box",p,size=[12.4,1.1,round(b-a,2)],at=[0,124,a],rotate=[0,0,i*45]) for i in range(4)]
# portals with stepped arches
for n,cs,w,h in(("main",[(0,3)],30,21),("side",both([50],3),25,16)):
    F+=[ar(f"{n}-porch",W,w,h,cs,Z2,10)]+[ar(f"{n}-step-{i}",W,w-3.2*(i+1),h,cs,9-1.25*i,12,True) for i in range(4)]
    d=w-16; F+=[ar(f"{n}-door-open",W,d,h,cs,Z1,12,True), bx(f"{n}-doors",S,d,h,[(x,y+h/2) for x,y in cs],Z1,Z2),
      bx(f"{n}-lintel",W,d+.4,2,[(x,y+h) for x,y in cs],Z1+1.6,6.4), bx(f"{n}-post",W,1.6,h,[(x,y+h/2) for x,y in cs],Z2,6.4),
      bx(f"{n}-hinges",W,d+.4,.9,[(x,y+k) for x,y in cs for k in(4,8,12)],Z2,4)]
    t=w*.866+h+3; F+=[f(f"{n}-hood","extrude",W,points=[[-w/2-2,h+6],[-w/2+.6,h+6],[0,t+9],[w/2-.6,h+6],[w/2+2,h+6],[0,t+14]],height=8,at=[R(x,y,Z2) for x,y in cs])]
    F+=[f(f"{n}-crockets","cylinder",W,diameter=2.4,height=8.8,at=[R(x+s*(w/2+1.6)*(1-k/5),y+h+6.8+(t+8-h-6)*k/5,Z2) for x,y in cs for s in(1,-1) for k in range(5)])]
# gallery of kings
xs=[-66+6*i for i in range(23)]; xs=[x for x in xs if abs(abs(x)-30)>3.2 and abs(abs(x)-68)>3]
F+=[bx("gallery",W,138,11,[(0,60.5)],Z2,7.5), ar("niches",W,4.4,5,[(x,56) for x in xs],4.4,9,True),
    bx("kings",W,2,4.6,[(x,58.6) for x in xs],4,6.8,corner_radius=.6), f("king-heads","cylinder",W,diameter=2,height=3.2,at=[R(x,61.8,4) for x in xs]),
    bx("gallery-ledge",W,140,1.6,[(0,55),(0,66.4)],Z2,8.6)]
# balustrades and cornices
F+=[bx("tower-rail",W,40,5,both([50],135.5),Z2,8), bx("nave-rail",W,60,5,[(0,111)],Z2,7.5),
    f("tower-rail-holes","cylinder",W,diameter=2.6,height=5,cut=True,at=[R(s*(50+x),135.5,4.6) for s in(1,-1) for x in range(-14,15,4)]),
    f("nave-rail-holes","cylinder",W,diameter=2.6,height=5,cut=True,at=[R(x,111,4.6) for x in range(-24,25,4)]),
    bx("cornices",W,40,1.4,both([50],132)+both([50],80)+both([50],138),Z2,9), bx("nave-cornice",W,60,1.4,[(0,107.8),(0,114.2)],Z2,8.4),
    f("gable-coping","extrude",W,points=[[-30,112],[-27,112],[0,142.5],[27,112],[30,112],[0,146]],height=5.2,at=[0,0,Z2])]
# buttresses that step back, with pinnacles
bs=[(s*x) for x in(32.4,67.6) for s in(1,-1)]
F+=[bx("buttress-low",W,4.8,54,[(x,27) for x in bs],Z2,11), bx("buttress-mid",W,4.4,34,[(x,70) for x in bs],Z2,10), bx("buttress-high",W,3.8,54,[(x,111) for x in bs],Z2,8.8),
    f("buttress-caps","extrude",W,points=[[-2.4,0],[2.4,0],[0,8]],height=7.8,at=[R(x,y,Z2) for x in bs for y in(52,86)]),
    f("pinnacles","extrude",W,points=[[-2.4,0],[2.4,0],[0,17]],height=6.4,at=[R(s*x,138,Z2) for x in(36.4,63.6) for s in(1,-1)])]
# spires
F+=[f("spire-rib","extrude",W,points=[[-2,0],[2,0],[.7,54],[-.7,54]],height=5,at=[R(s*50,138,Z2) for s in(1,-1)]),
    ar("spire-glass-again",W,4.5,7,both([50],146),Z1,12,True), ar("lucarne",W,7.5,7,both([50],145),Z2,8), ar("lucarne-open",W,4.5,7,both([50],146),Z1,12,True),
    bx("spire-bands",W,19,1.2,both([50],166),Z2,6.6), bx("spire-bands-high",W,11,1.2,both([50],178),Z2,6.6),
    f("spire-crockets","cylinder",W,diameter=2.2,height=5.4,at=[R(s*50+t*(14.4-13*k/9),139+55*k/9,Z2) for s in(1,-1) for t in(1,-1) for k in range(1,9)]),
    f("finials","cylinder",W,diameter=4.4,height=7.8,at=[R(x,y,Z2) for x,y in both([50],193)+[(0,146)]])]
F+=[bx("steps-1",W,140,2,[(0,1)],Z2,11),bx("steps-2",W,136,2,[(0,3)],Z2,9.6)]
F+=[f("glass-sheet","extrude",G,points=out,height=Z1)]
# gold only above everything else, so it is one filament change
g="gold"; T=11
F+=[f("gold-posts","cylinder",W,diameter=3.4,height=T-Z2,at=[R(x,y,Z2) for x,y in both([50],193)+[(0,146),(0,88)]+[(x,52.5) for x in bs]]),
    f("gold-balls","cylinder",g,diameter=3.4,height=1.2,top_diameter=2,at=[R(x,52.5,T) for x in bs]),
    bx("cross-up",g,1.4,7.5,both([50],193)+[(0,146)],T,T+1.2), bx("cross-over",g,5,1.4,both([50],194)+[(0,147)],T,T+1.2), f("rose-heart","cylinder",g,diameter=5,height=1.4,top_diameter=2.6,at=[0,88,T])]
F+=[f("cross-post","box",W,size=[4.8,8,T-Z2],corner_radius=1,at=[R(x,y,Z2) for x,y in both([50],193)+[(0,146)]]), f("rose-post","cylinder",W,diameter=5,height=T-Z2,at=[0,88,Z2]),f("rose-post-dark","cylinder",S,diameter=5,height=Z2-Z1,at=[0,88,Z1])]
F+=[f("gold-hoods","extrude",g,points=[[-1.1,0],[1.1,0],[0,5]],height=1.2,at=[R(x,y,T) for x,y in[(0,55)]+both([50],47)]),
    bx("hood-post",W,2.6,6,[(0,57.5)]+both([50],49.5),Z2,T)]
D["cathedral"]=(P(width=140,height=196),F)
# ---------------- abstract: strands twisting through each other --------------
A=[f("ground","revolve",points=[[0,0],[52,0],[52,2],[49,4.5],[44,4.5],[41,6],[36,6],[33,4],[26,4],[22,7],[12,7],[5,12],[4.5,30],[6,40],[17,58],[18.5,66],[17,74],[8,92],[3,112],[0,126]])]
n=18
for s,tag in((1,"a"),(-1,"b")):
    for i in range(n):
        t0=2*math.pi*(i+(0 if s==1 else .46))/n; tw=s*math.radians(128); H=150
        a=(44*math.cos(t0),44*math.sin(t0),2.5); b=(44*math.cos(t0+tw),44*math.sin(t0+tw),H)
        k=.80+.20*math.sin(3*t0+(0 if s==1 else 1.6)) ; b=tuple(p+(q-p)*k for p,q in zip(a,b))
        A.append(rod(f"strand-{tag}{i}","main",a,b,6.4 if i%3 else 8.4,3.4))
D["vortex"]=(P(radius=44,height=150),A)
# ---------------- futuristic: orbital habitat --------------------------------
h,d,gl,ac="hull","deck","lights","accent"
O=[f("hub","revolve",h,points=[[0,0],[20,0],[20,12],[16,18],[13,24],[13,28],[38,53],[41,56],[41,64],[38,67],[30,68.5],[30,71],[22,72.5],[22,78],[13,82],[10,88],[9,100],[17,108],[19,110],[19,115],[15,118],[7,121],[4,126],[0,126]])]
O+=polar("strut","extrude",h,6,0,0,30,plane="xz",points=[[50,8],[57,8],[37.5,54],[32,52],[31,47]],height=3)
O+=polar("strut-eye","cylinder",h,6,0,0,30,diameter=3,height=.1) and []
O+=[f("disc-grooves","revolve",h,cut=True,points=tube(r,r+.8,60,z)) if 0 else f(f"disc-groove-{r}","revolve",h,cut=True,points=[[r,z-.7],[r+.9,z-.7],[r+.9,z+3],[r,z+3]]) for r,z in((34,67.75),(26,69.7))]
O+=polar("disc-seam","box",h,18,33,66.9,10,size=[9,.7,3],cut=True)
O+=[f("light-ring","revolve",gl,points=tube(39.4,41.5,58,62)), f("tower-lights","revolve",gl,points=tube(18,19.5,111,114))]
O+=polar("mullion","box",h,30,40.8,57.5,0,size=[3,2.4,5]); O+=polar("tower-mullion","box",h,12,18.6,110.8,0,size=[3,2.2,3.4])
O+=[f("domes","revolve",h,points=[[0,66],[4.2,66],[4.2,69.5],[3.4,71.3],[2,72.6],[0,73]],at=ring(6,33.5,0,0))]
O+=polar("fin","extrude",h,6,0,0,30,plane="xz",points=[[12,70],[29,70],[29,74],[18,96],[14,104],[8,104]],height=2)
O+=polar("antenna","cylinder",h,3,36,66,20,diameter=2.6,height=16,top_diameter=1.6)
# landing deck
O+=[f("deck-ring","revolve",d,points=[[44,0],[62,0],[65,3],[65,9],[62,12],[46,12],[44,10]]), f("deck-hub","cylinder",d,diameter=42,height=12)]
O+=polar("spoke","box",d,6,32,0,30,size=[30,9,8]); O+=polar("spoke-rail","box",d,6,32,7,30,size=[28,3,5])
O+=[f("pads","cylinder",d,diameter=13,height=3,at=ring(6,54.5,11,0)), f("pad-ring","revolve",d,cut=True,points=tube(3.6,4.8,13.4,16),at=ring(6,54.5,0,0))]
O+=polar("pad-h","box",d,6,54.5,13.3,0,size=[4,1,3],cut=True)
O+=polar("greeble","box",d,24,59.5,11,7.5,size=[3,4,2.6]); O+=polar("greeble-in","box",d,12,48.5,11,15,size=[3,6,2])
O+=polar("port","box",d,18,64.6,3.6,0,size=[2.4,7,4.8]); O+=polar("port-slot","box",d,18,66.4,5.2,0,size=[2,4.6,1.6],cut=True)
O+=[f("spire","revolve",ac,points=[[0,125.5],[4,125.5],[4,128],[2.6,130],[2.6,136],[4.6,139],[4.6,141],[2,145],[1.2,160],[0,162]])]
D["orbital-habitat"]=(P(deck=130,height=162),O)
