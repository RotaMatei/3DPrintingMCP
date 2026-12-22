import math
def P(**kw): return [{"name":k,"value":v,"source":"assumed" if not isinstance(v,str) else "derived","why":"chosen for this showpiece"} for k,v in kw.items()]
def f(id,type,part="main",**kw): return {"id":id,"type":type,"part":part,**kw}
R=lambda *v:[round(x,4) for x in v]
def aim(a,b):
    """rotate so that +z points from a to b, and the distance"""
    d=[q-p for p,q in zip(a,b)]; n=math.dist(a,b); x,y,z=[v/n for v in d]
    return R(math.degrees(math.atan2(-y,z)),math.degrees(math.asin(x)),0),round(n,4)
def rod(id,part,a,b,d,top=None):
    r,n=aim(a,b); return f(id,"cylinder",part,diameter=d,height=n,at=R(*a),rotate=r,**({"top_diameter":top} if top is not None else {}))
def polar(id,type,part,n,r,z,start=0,**kw):
    return [f(f"{id}-{i}",type,part,at=R(r*math.cos(t),r*math.sin(t),z),rotate=[0,0,round(math.degrees(t),4)],**kw) for i in range(n) for t in [math.radians(start+360*i/n)]]
def ring(n,r,z,start=0,c=(0,0)): return [R(c[0]+r*math.cos(t),c[1]+r*math.sin(t),z) for i in range(n) for t in [math.radians(start+360*i/n)]]
def tube(r1,r2,z1,z2): return [[r1,z1],[r2,z1],[r2,z2],[r1,z2]]
def arch(w,h,n=7):
    """pointed arch, w wide, springing at height h, standing on the origin"""
    s=w/2; a=[(s-w+w*math.cos(t),h+w*math.sin(t)) for t in [math.radians(60*i/n) for i in range(n+1)]]
    return [R(-s,0),R(s,0)]+[R(*p) for p in a]+[R(-x,y) for x,y in a[-2::-1]]
