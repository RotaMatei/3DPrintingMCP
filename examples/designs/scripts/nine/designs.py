def P(**kw): return [{"name":k,"value":v,"source":"assumed" if not isinstance(v,str) else "derived","why":"my choice for this example"} for k,v in kw.items()]
def f(id,type,**kw): return {"id":id,"type":type,**kw}
def ring(n,r,start=0): return [(f"{r}*cos({start+360*i/n:g})",f"{r}*sin({start+360*i/n:g})") for i in range(n)]
D={}
D["electronics-case"]=(P(board_x=85,board_y=56,gap=1.5,wall=2,tall=28,post=5,w="board_x+2*(gap+wall)",d="board_y+2*(gap+wall)",px="board_x/2-4",py="board_y/2-4"),[
 f("body","box",size=["w","d","tall"],corner_radius=4), f("hollow","shell",thickness="wall",open=["+z"]),
 f("posts","cylinder",diameter=7,height="post+0.01",at=[[a,b,"wall-0.01"] for a in("px","-px") for b in("py","-py")]),
 f("pilots","hole",diameter=2.5,depth="post-1",at=[[a,b,"wall+post"] for a in("px","-px") for b in("py","-py")]),
 f("vents","box",cut=True,size=[2.5,10,14],at=[[x,"-d/2","wall+post+3"] for x in range(-24,25,6)]),
 f("floor-vents","box",cut=True,size=[3,30,10],at=[[x,0,-1] for x in range(-20,21,8)]),
 f("usb","box",cut=True,size=[10,"15+2*clearance",8],at=["w/2",-10,"wall+post+1"]),
 f("network","box",cut=True,size=[10,"17+2*clearance",14],at=["w/2",13,"wall+post+1"]),
 f("cable","hole",diameter=6,depth=8,direction="+x",at=["-w/2",0,"tall/2+2"]),
 f("ears","box",size=[14,16,3],corner_radius=4,at=[["w/2+4","0",0],["-w/2-4","0",0]]),
 f("ear-screws","hole",diameter="4+2*clearance",depth=6,at=[["w/2+6",0,3],["-w/2-6",0,3]]),
])
D["bearing-block"]=(P(bearing=22,bearing_w=7,shaft=8,axis=32,boss=36,long=24,base_x=86,base_t=10),[
 f("base","box",size=["base_x","long+8","base_t"],corner_radius=6),
 f("web","box",size=["boss","long","axis-4"],at=[0,0,4]),
 f("boss","cylinder",diameter="boss",height="long",direction="+y",at=[0,"-long/2","axis"]),
 f("gusset-right","extrude",plane="xz",points=[[0,0],[8,0],[0,18]],height=6,at=["boss/2-0.01",-3,"base_t-0.01"]),
 f("gusset-left","extrude",plane="xz",points=[[0,0],[-8,0],[0,18]],height=6,at=["-boss/2+0.01",-3,"base_t-0.01"]),
 f("pocket","hole",diameter="bearing+2*clearance",depth="bearing_w",direction="+y",at=[0,"-long/2","axis"]),
 f("shaft","hole",diameter="shaft+4",direction="+y",at=[0,"-long/2","axis"]),
 f("bolts","hole",diameter="5+2*clearance",counterbore={"diameter":10,"depth":4},at=[["base_x/2-10",0,"base_t"],["10-base_x/2",0,"base_t"]]),
 f("grease","hole",diameter=3,depth="boss/2-3",at=[0,4,"axis+boss/2"]),
 f("soft-rims","chamfer",size=1.2,near=[[0,"-long/2","axis+boss/2"],[0,"long/2","axis+boss/2"]]),
])
r1=ring(6,"bolt_r",30); r2=ring(4,"top_r",45)
D["pipe-manifold"]=(P(length=100,pipe=30,bore=20,axis="flange/2",flange=56,flange_t=6,bolt_r=22,top_r=16.5),[
 f("main","cylinder",diameter="pipe",height="length",direction="+x",at=["-length/2",0,"axis"]),
 f("foot","box",size=[44,34,"axis-6"],corner_radius=5),
 f("up","cylinder",diameter=24,height=42,at=[0,0,"axis"]),
 f("side","cylinder",diameter=20,height=36,direction="-y",at=[22,0,"axis"]),
 f("side-ring","cylinder",diameter=26,height=5,direction="-y",at=[22,-31,"axis"]),
 f("end-flanges","cylinder",diameter="flange",height="flange_t",direction="+x",at=[["-length/2",0,"axis"],["length/2-flange_t",0,"axis"]]),
 f("top-flange","cylinder",diameter=44,height=5,at=[0,0,"axis+37"]),
 f("bore","hole",diameter="bore",direction="+x",at=["-length/2",0,"axis"]),
 f("up-bore","hole",diameter=14,depth=42,at=[0,0,"axis+42"]),
 f("side-bore","hole",diameter=12,depth=36,direction="+y",at=[22,-36,"axis"]),
 f("bolts-a","hole",diameter="4+2*clearance",depth="flange_t",direction="+x",at=[["-length/2",a,"axis+"+b] for a,b in r1]),
 f("bolts-b","hole",diameter="4+2*clearance",depth="flange_t",direction="-x",at=[["length/2",a,"axis+"+b] for a,b in r1]),
 f("bolts-top","hole",diameter="3+2*clearance",depth=5,at=[[a,b,"axis+42"] for a,b in r2]),
])
N=40
hexa=lambda i:[[f"r*(1-0.2*sin({i*180/N:g}))*cos({k*60})",f"r*(1-0.2*sin({i*180/N:g}))*sin({k*60})"] for k in range(6)]
D["twisting-pen-holder"]=(P(r=42,step=2.5,twist=2,wall=2.4,inside="2*(r*0.8*cos(30)-wall)"),
 [f(f"layer-{i}","extrude",points=hexa(i),height="step+0.01",at=[0,0,f"{i}*step"],rotate=[0,0,f"{i}*twist"]) for i in range(N)]
 +[f("inside","hole",diameter="inside",depth=f"{N}*step-3",at=[0,0,f"{N}*step+0.01"])])
M=48
out=lambda k:f"r+8*sin({k*2.5*1.6:g})+wave*sin({k*2.5*9:g})"
D["rippled-vase"]=(P(r=32,wave=4,wall=2,floor=2.5),[
 f("vase","revolve",points=[[0,0]]+[[out(k),k*2.5] for k in range(M+1)]+[[out(k)+"-wall",k*2.5] for k in range(M,0,-1)]+[[0,"floor"]])])
S=24
D["staircase-tower"]=(P(r=40,rise=5,core=14),[f("ground","cylinder",diameter="2*r+10",height=3)]
 +[f(f"step-{i}","extrude",points=[[0,0],["r",0],["r*cos(16)","r*sin(16)"]],height=f"{i+1}*rise",at=[0,0,2.99],rotate=[0,0,i*15]) for i in range(S)]
 +[f("column","cylinder",diameter="core",height=f"{S}*rise+16"),f("roof","cylinder",diameter="core+10",top_diameter=0,height=20,at=[0,0,f"{S}*rise+15.99"]),
   f("door","box",cut=True,size=[14,16,20],at=[0,"-r",2.99]),f("door-arch","cylinder",cut=True,diameter=14,height=16,direction="+y",at=[0,"-r-8",22.98])])
D["robot-pen-buddy"]=(P(body_x=50,body_y=36,body_z=42,leg=14,head=44),[
 f("body","box",size=["body_x","body_y","body_z"],corner_radius=5,at=[0,0,"leg-0.01"]),
 f("feet","box",size=[20,44,"leg"],corner_radius=5,at=[[-14,-3,0],[14,-3,0]]),
 f("neck","cylinder",diameter=26,height=6,at=[0,0,"leg+body_z-1"]),
 f("head","box",size=["head","body_y",34],corner_radius=6,at=[0,0,"leg+body_z+4"]),
 f("ears","cylinder",diameter=14,height=5,direction="+x",at=[["head/2-0.01",0,"leg+body_z+21"]]),
 f("ears-left","cylinder",diameter=14,height=5,direction="-x",at=["-head/2+0.01",0,"leg+body_z+21"]),
 f("arms","box",size=[9,14,32],corner_radius=3,at=[["body_x/2+4.4",-2,"leg+6"],["-body_x/2-4.4",-2,"leg+6"]]),
 f("eyes","cylinder",diameter=13,height=2.5,direction="-y",at=[[-10,"-body_y/2+0.01","leg+body_z+25"],[10,"-body_y/2+0.01","leg+body_z+25"]]),
 f("pupils","hole",diameter=6,depth=4,direction="+y",at=[[-9,"-body_y/2-2.5","leg+body_z+24"],[11,"-body_y/2-2.5","leg+body_z+24"]]),
 f("mouth","box",cut=True,size=[22,4,3],at=[0,"-body_y/2","leg+body_z+10"]),
 f("teeth","box",cut=True,size=[2,4,7],at=[[x,"-body_y/2","leg+body_z+8"] for x in(-8,0,8)]),
 f("buttons","cylinder",diameter=6,height=2,direction="-y",at=[[x,"-body_y/2+0.01","leg+28"] for x in(-12,0,12)]),
 f("belly","box",cut=True,size=[30,3,10],at=[0,"-body_y/2","leg+8"]),
 f("pens","hole",diameter=11,depth=55,at=[[-12,2,"leg+body_z+38"],[0,2,"leg+body_z+38"],[12,2,"leg+body_z+38"]]),
])
D["cat-key-hanger"]=(P(face=84,t=5,hook=22),[
 f("face","cylinder",diameter="face",height="t"),
 f("ear-right","extrude",points=[[6,34],[38,14],[36,58]],height="t"), f("ear-left","extrude",points=[[-6,34],[-36,58],[-38,14]],height="t"),
 f("bar","box",size=[110,18,"t"],corner_radius=8,at=[0,-40,0]),
 f("eye-whites","cylinder",diameter=20,height=2,at=[[-17,8,"t-0.01"],[17,8,"t-0.01"]]),
 f("pupils","box",cut=True,size=[4,15,3],corner_radius=1.9,at=[[-17,8,"t"],[17,8,"t"]]),
 f("nose","extrude",points=[[-6,-6],[0,-13],[6,-6]],height=3,at=[0,0,"t-0.01"]),
 f("mouth","box",size=[1.6,9,1.5],at=[0,-16,"t-0.01"]),
 f("whiskers-a","box",size=[26,1.6,1.5],at=[[-24,-12,"t-0.01"],[24,-12,"t-0.01"]]),
 f("whisker-b","box",size=[26,1.6,1.5],at=[24,-17,"t-0.01"],rotate=[0,0,-12]), f("whisker-c","box",size=[26,1.6,1.5],at=[-24,-17,"t-0.01"],rotate=[0,0,12]),
 f("hooks","cylinder",diameter=7,height="hook",at=[[-42,-40,"t-0.01"],[0,-40,"t-0.01"],[42,-40,"t-0.01"]]),
 f("paws","cylinder",diameter=7,top_diameter=13,height=4,at=[[-42,-40,"t+hook-0.02"],[0,-40,"t+hook-0.02"],[42,-40,"t+hook-0.02"]]),
 f("screws","hole",diameter="4+2*clearance",countersink={"diameter":8},at=[[-28,34,"t"],[28,34,"t"]]),
])
fin=lambda n,a:f(n,"extrude",plane="xz",points=[[18,0],[46,0],[46,14],[24,52],[18,52]],height=4,at=[0,0,0],rotate=[0,0,a])
D["rocket-money-box"]=(P(wall=2.4,coin=28,slot=3.2),[
 f("body","revolve",points=[[0,0],[20,0],[26,20],[28,45],[27,75],[22,105],[12,130],[0,146]]),
 f("hollow","revolve",cut=True,points=[[0,"wall"],["20-wall","wall"],["26-wall",20],["28-wall",45],["27-wall",75],["22-wall",105],["12-wall",130],[0,"146-2*wall"]]),
 *[fin(f"fin-{a}",a) for a in(45,135,225,315)],
 f("porthole","cylinder",diameter=24,height=7,direction="-y",at=[0,-24,70]),
 f("window","hole",diameter=16,depth=4,direction="+y",at=[0,-31,70]),
 f("coin-slot","box",cut=True,size=["slot",30,"coin"],at=[0,22,82]),
 f("plug-hole","hole",diameter=30,depth=5,direction="+z",at=[0,0,0]),
])
