import base64, hashlib, io, json
import streamlit.components.v1 as components
from overlay import overlay_pdf

HTML = """
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Kalam&family=Caveat&family=Courier+Prime&family=Roboto+Slab&family=Mandali&family=Ramabhadra&display=swap">
<style>
body{margin:0;font-family:sans-serif}
#f{position:relative;margin-bottom:8px}
#fb,#fm div{padding:10px 16px;font-size:18px;background:#fff;color:#000;cursor:pointer}
#fb{border:1px solid #ccc;border-radius:12px}
#fm{display:none;position:absolute;z-index:2;border:1px solid #ccc;min-width:220px}
#w{position:relative;display:inline-block;max-width:100%}
canvas{display:block;max-width:100%;max-height:700px;touch-action:manipulation}
#box{position:absolute;display:none;transform:translateY(-50%);border:0;outline:0;padding:0;
 background:transparent;color:#000;caret-color:#007bff}
#dl{margin-top:8px;width:100%;padding:12px;border:0;border-radius:24px;background:#007bff;color:#fff;font-size:16px}
</style>
<div id="f"><button id="fb">Font: Normal ▾</button><div id="fm"></div></div>
<div id="w"><canvas id="c"></canvas><input id="box" enterkeyhint="enter" autocomplete="off"></div>
<button id="dl">Export</button>
<script>
const c=document.getElementById("c"),g=c.getContext("2d"),box=document.getElementById("box");
const fb=document.getElementById("fb"),fm=document.getElementById("fm");
const img=new Image(),AUTO=__AUTO__;let items=[],cur=null,font="sans-serif";
const fonts={"Normal":"sans-serif","Handwriting":"Kalam","Cursive":"Caveat","Typewriter":"Courier Prime",
 "Formal":"Roboto Slab","తెలుగు Mandali":"Mandali","తెలుగు Bold":"Ramabhadra"};
const get=(st,k)=>{try{return JSON.parse(window[st].getItem(k))}catch(e){return null}};
const put=(st,k,v)=>{try{window[st].setItem(k,JSON.stringify(v))}catch(e){}};
const now=t=>t===cur?box.value:t.text;
const save=()=>put("sessionStorage","__KEY__",items.filter(t=>t.o!==undefined?now(t)!==t.o:now(t))
 .map(t=>({i:t.i,o:t.o,x:t.x,y:t.y,text:now(t)})));
const css=(px,f)=>px+'px "'+f+'",sans-serif';
const plain=(px,f)=>f==="sans-serif"?px+"px sans-serif":css(px,f);
const size=t=>t.s||Math.round(c.width/40);
const load=()=>document.fonts.load(css(20,font),items.map(t=>t.text).join("")+box.value||"A").then(draw);
function fit(t){
 let s=size(t);g.font=plain(s,font);
 while(t.w&&s>size(t)*0.6&&g.measureText(t.text).width>t.w){s--;g.font=plain(s,font)}
}
function draw(){
 g.drawImage(img,0,0);g.textBaseline="middle";g.fillStyle="#000";
 items.forEach(t=>{if(t!==cur){fit(t);g.fillText(t.text,t.x,t.y,t.w||c.width)}});
}
function done(){
 if(!cur)return;
 cur.text=box.value;
 if(!cur.text&&cur.o===undefined)items=items.filter(t=>t!==cur);
 cur=null;box.style.display="none";draw();save();load();
}
function edit(){
 const r=c.getBoundingClientRect(),k=c.width/r.width;
 box.value=cur.text;box.style.fontFamily=font;
 Object.assign(box.style,{display:"block",left:cur.x/k+"px",top:cur.y/k+"px",
  width:Math.max(20,r.width-cur.x/k)+"px",fontSize:size(cur)/k+"px"});
 draw();box.focus();
}
c.onclick=e=>{
 done();
 const r=c.getBoundingClientRect(),k=c.width/r.width,s=c.width/40;
 const x=(e.clientX-r.left)*k,y=(e.clientY-r.top)*k;
 cur=[...items].reverse().find(t=>{fit(t);
  return x>=t.x-4&&x<=t.x+(t.w||g.measureText(t.text).width)&&Math.abs(y-t.y)<Math.max(size(t),s*.7)});
 if(!cur){cur={x:x,y:y,text:""};items.push(cur)}
 edit();
};
box.onblur=done;
box.oninput=save;
box.onkeydown=e=>{
 if(e.key!=="Enter")return;
 e.preventDefault();
 const x=cur.x,y=cur.y+c.width/40*1.6;
 done();
 if(y>c.height){box.blur();return}
 cur={x:x,y:y,text:""};items.push(cur);edit();box.scrollIntoView({block:"nearest"});
};
fb.onmousedown=fm.onmousedown=e=>e.preventDefault();
fb.onclick=()=>fm.style.display=fm.style.display==="block"?"none":"block";
for(const [name,f] of Object.entries(fonts)){
 const d=document.createElement("div");d.textContent=name+"  Abc 123";d.style.fontFamily=f;fm.appendChild(d);
 d.onclick=()=>{
  font=f;put("localStorage","tapfont",name);fm.style.display="none";fb.textContent="Font: "+name+" ▾";
  box.style.fontFamily=f;load();
 };
}
document.getElementById("dl").onclick=()=>{
 done();
 c.toBlob(b=>{const a=document.createElement("a");a.href=URL.createObjectURL(b);
  a.download="filled_form.png";document.body.appendChild(a);a.click();a.remove()});
};
img.onload=()=>{
 c.width=img.width;c.height=img.height;items=AUTO.map(a=>({...a,o:a.text}));
 for(const e of get("sessionStorage","__KEY__")||[]){
  if(e.i===undefined){items.push({x:e.x,y:e.y,text:e.text});continue}
  const t=items.find(t=>t.i===e.i);
  if(t&&t.o===e.o)t.text=e.text;
 }
 const n=get("localStorage","tapfont");
 if(fonts[n]){font=fonts[n];fb.textContent="Font: "+n+" ▾"}
 draw();load();
};
img.src="data:image/png;base64,__IMG__";
</script>
"""


def _auto_items(W, H, fields, values):
    # Same box positions as overlay.py, but kept as editable text
    items = []
    for i, (f, v) in enumerate(zip(fields, values)):
        box = f.get("box")
        if isinstance(box, (list, tuple)) and box and isinstance(box[0], (list, tuple)):
            box = box[0]
        photo = f.get("type") == "photo" or "photo" in str(f.get("field_en", "")).lower()
        if not box or len(box) != 4 or photo or not v:
            continue
        y0, x0, y1, x1 = [b * 1000 for b in box] if max(box) <= 1.5 else box
        left, top = x0 * W / 1000, y0 * H / 1000
        w, h = (x1 - x0) * W / 1000, (y1 - y0) * H / 1000
        if h < H * 0.025:
            top, h = max(0, top + h - H * 0.025), H * 0.025
        if w < 5:
            continue
        items.append({"i": i, "x": left + 4, "y": top + h * 0.42, "w": w - 8,
                      "s": max(10, int(min(h * 0.55, W * 0.022))), "text": str(v)})
    return items


def tap_to_fill(img, fields, values, user=None):
    # Empty values: overlay.py adds only the photo, no text
    _, base = overlay_pdf(img, fields, [""] * len(fields), user)
    buf = io.BytesIO()
    base.save(buf, format="PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    auto = json.dumps(_auto_items(*base.size, fields, values)).replace("<", "\\u003c")
    key = "tap_" + hashlib.md5((str(fields) + str(base.size)).encode()).hexdigest()
    page = HTML.replace("__KEY__", key).replace("__AUTO__", auto).replace("__IMG__", data)
    components.html(page, height=830, scrolling=True)
