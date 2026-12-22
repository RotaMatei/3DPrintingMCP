from lib import *
D={}; C=34                      # height of the crankshaft
BK,ME,RD,CU="black","metal","red","copper"
CY=[-35+14*i for i in range(6)] # cylinder centres along the crankshaft
def on(side,s,u):               # point on a bank: s along the cylinders, u sideways, away from the V
    return side*(.5*s+.8660254*u), C+.8660254*s-.5*u
def bank(id,part,side,s,u,xs,size,**k): 
    y,z=on(side,s,u); return f(id,"box",part,size=size,at=[R(x,y,z) for x in xs],rotate=[-30*side,0,0],**k)
def pin(id,part,side,sus,xs,d,h,**k):
    return f(id,"cylinder",part,diameter=d,height=h,at=[R(x,*on(side,s,u)) for x in xs for s,u in sus],rotate=[-30*side,0,0],**k)
def xcyl(id,part,d,x0,x1,yz,**k): return f(id,"cylinder",part,diameter=d,height=abs(x1-x0),direction="+x" if x1>x0 else "-x",at=[R(x0,y,z) for y,z in yz],**k)
def ngon(n,r,start=0,c=(0,0)): return [R(c[0]+r*math.cos(t),c[1]+r*math.sin(t)) for i in range(n) for t in [math.radians(start+360*i/n)]]
E=[f("base","box",BK,size=[212,126,4],corner_radius=6,at=[18,0,0]),
 f("base-edge","chamfer",BK,size=1.2,side="+z"),
 f("sump","extrude",BK,plane="yz",points=[[-15,3.9],[15,3.9],[18,19],[-18,19]],height=88,at=[-44,0,0]),
 f("sump-fins","box",BK,size=[1.4,38,12],at=[[x,0,5] for x in range(-40,42,8)]),
 f("crankcase","extrude",ME,plane="yz",points=[[-20,18],[20,18],[21,22],[21,36],[17,46],[-17,46],[-21,36],[-21,22]],height=90,at=[-45,0,0]),
 f("case-ribs","box",ME,size=[1.6,44,16],at=[[x+7,0,20] for x in[-49]+CY]),
 f("core-plugs","cylinder",ME,diameter=6,height=43.2,direction="+y",at=[[x,-21.6,30] for x in CY]),
 f("plinth-rear","box",BK,size=[62,20,16],at=[80,0,3.9]),
 f("valley","box",ME,size=[86,18,30],at=[0,0,42])]
for s,t in((1,"left"),(-1,"right")):
    E+=[bank(f"block-{t}",ME,s,8,0,[0],[88,27,27]), bank(f"head-{t}",ME,s,34.6,0,[0],[90,28.6,10]), bank(f"gasket-{t}",ME,s,34,0,[0],[88.6,26,1]),
      bank(f"bores-{t}",ME,s,14,13.2,CY,[9.5,1.8,18]),
      pin(f"head-bolts-{t}",ME,s,[(44,13)],[c+7 for c in CY[:-1]]+[-42,42],2.4,1.4),
      bank(f"ports-{t}",ME,s,35.6,14.4,CY,[10,2.6,8])]
    E+=[f(f"port-hole-{t}","cylinder",ME,diameter=4.6,height=4,cut=True,at=[R(x,*on(s,39.6,13.4)) for x in CY],rotate=[-30*s-90*s,0,0]),
      bank(f"cover-{t}",RD,s,44.5,0,[0],[88,22,6]), bank(f"cover-top-{t}",RD,s,50,0,[0],[85,17,3]),
      bank(f"cover-fins-{t}",RD,s,52.6,0,[0],[80,1.2,1.6]), bank(f"cover-fins-out-{t}",RD,s,52.6,5.4,[0],[80,1.2,1.6]), bank(f"cover-fins-in-{t}",RD,s,52.6,-5.4,[0],[80,1.2,1.6]),
      bank(f"cover-feet-{t}",RD,s,44.4,0,[c+7 for c in CY[:-1]]+[-42,42],[4,25.4,2.2]),
      pin(f"coil-{t}",CU,s,[(52.4,0)],CY,5.6,3), pin(f"coil-cap-{t}",CU,s,[(55,0)],CY,3,1.8)]
E+=[pin("oil-cap",CU,1,[(52.4,2.6)],[-41],7,3.4)]
# intake: a gallery in the V with twelve trumpets
E+=[f("gallery","box",ME,size=[84,15,10],at=[0,0,66]), f("fuel-rail","box",CU,size=[82,2.4,3.4],at=[0,0,75.9]),
  f("trumpets","cylinder",CU,diameter=5.6,top_diameter=5.6,height=8.1,at=[[x,y,75.9] for x in CY for y in(4.4,-4.4)]),
  f("trumpet-mouths","cylinder",CU,diameter=5.6,top_diameter=8,height=5,at=[[x,y,83.99] for x in CY for y in(4.4,-4.4)]),
  f("trumpet-bores","cylinder",CU,diameter=3.6,top_diameter=6.2,height=9.1,cut=True,at=[[x,y,80] for x in CY for y in(4.4,-4.4)])]
# front: timing cover, pulleys and belt
tc=[[-20,20],[20,20],[24,42],[34.5,72],[13,84.5],[0,64],[-13,84.5],[-34.5,72],[-24,42]]
E+=[f("timing-cover","extrude",ME,plane="yz",points=tc,height=5,at=[-49.9,0,0]),
  xcyl("cover-screws",ME,2.4,-49.8,-51.2,[(y*.9,C+(z-C)*.93) for y,z in tc]+[(12,60),(-12,60),(22,55),(-22,55)])]
pl=[(0,C,11),(23,52,6.5),(-23,52,6.5),(0,56,7.5)]
E+=[xcyl(f"pulley-{i}",ME,2*r_,-49.8,-59,[(y,z)]) for i,(y,z,r_) in enumerate(pl)]
E+=[xcyl(f"groove-{i}",ME,2*r_-5,-60,-57.6,[(y,z)],cut=True) for i,(y,z,r_) in enumerate(pl)]+[xcyl(f"pulley-hub-{i}",ME,4.2,-49.8,-60.4,[(y,z)]) for i,(y,z,r_) in enumerate(pl)]
def hull(cs,g):
    pts=sorted((y+(r_+g)*math.cos(k*math.pi/18),z+(r_+g)*math.sin(k*math.pi/18)) for y,z,r_ in cs for k in range(36)); h=[]
    for ps in(pts,pts[::-1]):
        q=[]
        for p in ps:
            while len(q)>1 and (q[-1][0]-q[-2][0])*(p[1]-q[-2][1])-(q[-1][1]-q[-2][1])*(p[0]-q[-2][0])<=0: q.pop()
            q.append(p)
        h+=q[:-1]
    return [R(*p) for p in h]
E.insert(-8,f("belt","extrude",ME,plane="yz",points=hull(pl[:3],1.3),height=4,at=[-57,0,0])); E.insert(-8,f("belt-inside","extrude",ME,plane="yz",cut=True,points=hull(pl[:3],-.2),height=6.5,at=[-57.5,0,0]))
# accessories on the base
E+=[f("oil-filter","cylinder",BK,diameter=12,height=17,at=[-34,-30,3.9]), f("filter-top","cylinder",ME,diameter=9,height=3,at=[-34,-30,20.8]), f("filter-pipe","box",ME,size=[4,14,3],at=[-34,-24,22]),
  f("mounts","box",BK,size=[9,9,16],at=[[x,y,3.9] for x in(-20,28) for y in(24,-24)]), f("mount-tops","box",ME,size=[9,9,6],at=[[x,y,19.8] for x in(-20,28) for y in(24,-24)]), f("starter","cylinder",ME,diameter=11,height=27,direction="+x",at=[22.6,-25,29])]
# bell housing and gearbox
E+=[xcyl("bell-flange",ME,58,44.9,49,[(0,C)]), f("bell","cylinder",ME,diameter=54,top_diameter=38,height=20,direction="+x",at=[48.9,0,C]),
  xcyl("bell-bolts",ME,3,48.8,51,[(27*math.cos(k*math.pi/7+.22),C+27*math.sin(k*math.pi/7+.22)) for k in range(14)])]
E+=[f(f"bell-rib-{i}","extrude",ME,plane="xz",points=[[49,20],[49,28.4],[69,20.4],[69,14]],height=2,at=R(0,math.sin(math.radians(i*45+22.5))*1,C-math.cos(math.radians(i*45+22.5))*1),rotate=[i*45+22.5,0,0]) for i in range(8)]
oc=lambda a,b,c:[[-a,-b+c],[-a+c,-b],[a-c,-b],[a,-b+c],[a,b-c],[a-c,b],[-a+c,b],[-a,b-c]]
E+=[f("gear-case","extrude",ME,plane="yz",points=oc(17,18,6),height=46,at=[68,0,C]), f("gear-ribs","extrude",ME,plane="yz",points=oc(18.6,19.6,6.6),height=1.6,at=[[x,0,C] for x in(74,81,88,95,102)]),
  f("gear-joint","extrude",ME,plane="yz",points=oc(20,21,7),height=3,at=[[67.5,0,C],[107,0,C]]),
  xcyl("joint-bolts",ME,2.6,110,111.6,[(17.4*a,C+17.6*b) for a in(-1,0,1) for b in(-1,1)]+[(18.4*a,C) for a in(-1,1)]),
  f("side-cover","box",ME,size=[24,41,16],at=[89,0,C-8]), f("cover-bolts","cylinder",ME,diameter=2.2,height=42.6,direction="+y",at=[[89+x,-21.3,C+z] for x in(-9.5,0,9.5) for z in(-6,6)]),
  xcyl("output-shaft",ME,13,113.9,119,[(0,C)]), xcyl("output-flange",ME,20,118.9,122,[(0,C)]), xcyl("flange-bolts",ME,2.6,121.9,123.2,[(7*math.cos(k*math.pi/3),C+7*math.sin(k*math.pi/3)) for k in range(6)]),
  f("shift-tower","cylinder",ME,diameter=14,top_diameter=9,height=8,at=[92,0,C+17.9]), f("shift-boot","cylinder",RD,diameter=8,top_diameter=4.4,height=7,at=[92,0,C+25.8]),
  rod("shift-lever",CU,(92,0,C+30),(98,0,C+50),3), f("shift-knob","revolve",CU,points=[[0,-4],[2,-3.4],[4,0],[3.4,2.6],[2,3.8],[0,4.2]],at=[98.6,0,C+52])]
# name plate and mounts for the turbochargers and the radiator
def word(x,y): 
    v=lambda x:[[x,y+9],[x+2.2,y+9],[x+4,y+3.4],[x+5.8,y+9],[x+8,y+9],[x+5,y],[x+3,y]]
    return [f("plate-v","extrude",ME,points=v(x),height=1.4,at=[0,0,3.8]), f("plate-1","extrude",ME,points=[[x+11,y],[x+13.4,y],[x+13.4,y+9],[x+11.8,y+9],[x+9.8,y+7],[x+9.8,y+5.4],[x+11,y+6.2]],height=1.4,at=[0,0,3.8]),
      f("plate-2","extrude",ME,points=[[x+16,y],[x+23,y],[x+23,y+1.9],[x+19.4,y+1.9],[x+23,y+5.2],[x+23,y+7.6],[x+21.4,y+9],[x+17.4,y+9],[x+16,y+7.4],[x+16,y+6.2],[x+18.2,y+6.2],[x+18.2,y+7.1],[x+20.7,y+7.1],[x+20.7,y+5.8],[x+16,y+1.7]],height=1.4,at=[0,0,3.8])]
E+=word(78,-52)
PEG=[(-12,50),(24,50)]
E+=[f("pegs","cylinder",ME,diameter=4,height=3.6,at=[[x,s*y,3.9] for x,y in PEG for s in(1,-1)])]
RX=-78
E+=[f("rad-seat","box",BK,size=[16,56,8],corner_radius=2,at=[RX,0,3.9]), f("rad-slot","box",BK,size=["8+2*clearance",60,12],at=[RX,0,5],cut=True)]
D["v12-engine"]=(P(cylinder_spacing=14,bank_angle=60),E)
# ---------------- turbocharger with its exhaust manifold, one per bank --------
def turbo(s):
    y0,z0=on(1,39.6,17.4); LY,LZ=47,53; T=[]; Y=lambda y:s*y
    pw=[[-14,4],[26,4],[26,8.5],[41,45],[41,52],[-41,52],[-41,45],[-14,8.5]]
    T+=[f("foot","box",BK,size=[50,17,4.4],corner_radius=3,at=[6,Y(51),4]), f("shield","extrude",CU,plane="xz",points=pw,height=2.6,at=[0,Y(47)-1.3,0]),
      f("shield-holes","cylinder",CU,diameter=6,height=12,direction="+y",cut=True,at=[[x,Y(47)-6,42] for x in(-30,-20,20,30)])]
    T+=[f("log","cylinder",CU,diameter=8.6,height=84,direction="+x",at=[-42,Y(LY),LZ])]
    T+=[rod(f"runner-{i}",CU,(x,Y(LY),LZ),(x,Y(y0),z0),6.4) for i,x in enumerate(CY)]
    T+=[f("turbine","cylinder",CU,diameter=27,height=11,direction="+x",at=[-8,Y(52),24]), f("turbine-lip","cylinder",CU,diameter=22,height=14,direction="+x",at=[-9.6,Y(52),24]),
      f("downpipe","cylinder",CU,diameter=15,height=14,direction="-x",at=[-7.9,Y(52),24]), f("downpipe-bore","hole",CU,diameter=11,depth=11,direction="+x",at=[-21.9,Y(52),24]),
      f("riser","box",CU,size=[10,9,20],at=[-2.6,Y(48.6),34]), f("cartridge","cylinder",ME,diameter=15,height=12,direction="+x",at=[2.9,Y(52),24]),
      f("compressor","cylinder",ME,diameter=29,height=11,direction="+x",at=[13,Y(52),24]), f("compressor-lip","cylinder",ME,diameter=23,height=14.4,direction="+x",at=[11.4,Y(52),24]),
      f("inlet","cylinder",ME,diameter=17,height=8,direction="+x",at=[25.4,Y(52),24]), f("inlet-ring","cylinder",ME,diameter=19.4,height=2.4,direction="+x",at=[31,Y(52),24]),
      f("inlet-bore","hole",ME,diameter=14.6,depth=8,direction="-x",at=[33.4,Y(52),24]), f("impeller","cylinder",CU,diameter=6,top_diameter=2.4,height=6,direction="+x",at=[25.3,Y(52),24])]
    T+=[f(f"blade-{i}","box",CU,size=[3.4,14.8,1],at=[27,Y(52),23.5]if 0 else R(27,Y(52)+.5*math.sin(math.radians(i*45)),24-.5*math.cos(math.radians(i*45))),rotate=[i*45,0,0]) for i in range(4)]
    T+=[f("volute-out","cylinder",ME,diameter=10,height=15,at=[18.5,Y(61),24]), f("volute-lip","cylinder",ME,diameter=12.4,height=2.6,at=[18.5,Y(61),37]), f("volute-bore","hole",ME,diameter=7,depth=9,at=[18.5,Y(61),39.6]),
      f("saddle-hot","box",CU,size=[9,14,8],at=[-2.5,Y(52),8.3]), f("saddle-cold","box",ME,size=[9,14,8],at=[18.5,Y(52),8.3]),
      f("peg-holes","hole",BK,diameter="4+2*clearance",depth=4.2,direction="+z",at=[[x,Y(y),4] for x,y in PEG])]
    return T
D["turbo-left"]=(P(length=84),turbo(1)); D["turbo-right"]=(P(length=84),turbo(-1))
# ---------------- radiator with fan, printed lying on its back ---------------
W,H=104,66
Q=[f("core","box",ME,size=[W-14,H-4,5]), f("core-cells","box",ME,cut=True,size=[(W-14-1)/9-1,1.9,4.8],at=[R(x,y,-1) for x in[-(W-14)/2+.5+((W-14-1)/9)*(k+.5) for k in range(9)] for y in[-27+3.375*j for j in range(17)]]),
 f("tanks","box",BK,size=[9,H,8],corner_radius=2,at=[[W/2-4.5,0,0],[4.5-W/2,0,0]]), f("rails","box",BK,size=[W-10,4,8],at=[[0,H/2-2,0],[0,2-H/2,0]]),
 f("tank-ribs","box",BK,size=[9.8,1.4,9],at=[[s*(W/2-4.5),y,0] for s in(1,-1) for y in range(-26,27,6)]),
 f("shroud","box",BK,size=[W-10,H-4,2],at=[0,0,4.9]), f("shroud-hole","cylinder",BK,cut=True,diameter=56,height=6,at=[0,0,5]),
 f("shroud-ring","revolve",BK,points=tube(28,30,4.9,10)),
 f("fan-hub","cylinder",RD,diameter=15,height=5.4,at=[0,0,4.9]), f("fan-nose","cylinder",RD,diameter=11,top_diameter=6,height=2,at=[0,0,10.2])]
Q+=polar("fan-blade","extrude",RD,7,0,4.9,0,points=[[5,-2.6],[14,-5.6],[25,-7],[26.6,-1],[25.6,4.6],[15,2.8],[5,2.6]],height=3)
Q+=polar("fan-edge","box",RD,7,16,7.8,-8,size=[19,1.4,1.4])
Q+=[f("fan-ring","revolve",RD,points=tube(25.2,26.8,4.9,8.6)),
 f("cap-neck","cylinder",CU,diameter=8.2,height=4,at=[W/2-4.5,H/2-8,7.9]), f("cap","cylinder",CU,diameter=11.6,height=2,at=[W/2-4.5,H/2-8,10.9]), f("cap-grip","box",CU,size=[9,2,1.4],at=[W/2-4.5,H/2-8,12.8]),
 f("hose-neck","cylinder",CU,diameter=8.2,height=9,at=[[4.5-W/2,H/2-10,7.9]]), f("hose-bore","hole",CU,diameter=6,depth=7,at=[4.5-W/2,H/2-10,16.9]),
 f("foot","box",BK,size=[50,8,8],at=[0,-H/2-3.9,0])]
D["radiator"]=(P(width=W,height=H),Q)
