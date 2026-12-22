import os,json,io; os.environ["PRINT_PREP_HOME"]="work/nine/home"
from print_prep import store,render
from PIL import Image,ImageDraw,ImageFont
ids=json.load(open("work/nine/ids.json")); S=600
O=[("Complex","electronics-case",[-50,35]),("Complex","bearing-block",[-50,25]),("Complex","pipe-manifold",[-50,25]),("Funky","twisting-pen-holder",[-60,25]),("Funky","rippled-vase",[-50,20]),("Funky","staircase-tower",[-70,25]),("Playful","robot-pen-buddy",[-65,18]),("Playful","cat-key-hanger",[-90,60]),("Playful","rocket-money-box",[-65,10])]
s=Image.new("RGB",(3*S,3*S+0),"white"); d=ImageDraw.Draw(s); f=ImageFont.load_default(24)
for i,(k,n,v) in enumerate(O):
    im=Image.open(io.BytesIO(render.render(store.get(ids[n]),[v],size=S-60))).convert("RGB"); ImageDraw.Draw(im).rectangle((0,0,330,24),fill="white")
    x,y=i%3*S,i//3*S; s.paste(im,(x+30,y+50)); d.text((x+S/2,y+24),f"{k}: {n.replace('-',' ')}",fill="black",font=f,anchor="mm")
s.save("work/nine/overview.png")
