import base64
import io

import streamlit.components.v1 as components
from PIL import Image

HTML = """
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{margin:0;font-family:sans-serif}
button{padding:10px 14px;margin:0 6px 8px 0;font-size:15px}
#wrap{position:relative;display:inline-block;max-width:100%}
canvas{display:block;max-width:100%;max-height:700px}
#box{position:absolute;display:none;transform:translateY(-50%);border:0;outline:0;
     padding:0;margin:0;background:transparent;color:#000;caret-color:#007bff;font-family:sans-serif}
#dl{float:right;background:#007bff;color:#fff;border:0;border-radius:24px;padding:10px 24px}
</style>
<button id="undo">Undo</button><button id="minus">A-</button><button id="plus">A+</button><button id="dl">Export</button>
<br>
<div id="wrap"><canvas id="c"></canvas><input id="box" enterkeyhint="done"></div>
<script>
const c=document.getElementById("c"), g=c.getContext("2d"), box=document.getElementById("box");
const img=new Image(); let items=[], cur=null, last=null, scale=1;
const size=()=>Math.round(c.width/32*scale);
const font=t=>t.s+"px sans-serif";
function draw(){
  g.drawImage(img,0,0); g.fillStyle="#000"; g.textBaseline="middle";
  items.forEach(t=>{ if(t!==cur){ g.font=font(t); g.fillText(t.text,t.x,t.y); } });
}
function done(){
  if(!cur) return;
  cur.text=box.value;
  if(!cur.text) items=items.filter(t=>t!==cur);
  cur=null; box.style.display="none"; draw();
}
c.onclick=e=>{
  done();
  const r=c.getBoundingClientRect(), k=c.width/r.width;
  const x=(e.clientX-r.left)*k, y=(e.clientY-r.top)*k;
  cur=items.find(t=>{ g.font=font(t);
    return x>=t.x && x<=t.x+g.measureText(t.text).width && Math.abs(y-t.y)<t.s; });
  if(!cur){ cur={x:x,y:y,text:"",s:size()}; items.push(cur); }
  edit(); draw(); box.focus();
};
function edit(){
  const r=c.getBoundingClientRect(), k=c.width/r.width;
  last=cur; box.value=cur.text; box.style.display="block";
  box.style.left=cur.x/k+"px"; box.style.top=cur.y/k+"px";
  box.style.width=Math.max(20,r.width-cur.x/k)+"px";
  box.style.fontSize=cur.s/k+"px";
}
function resize(f){
  scale*=f;
  if(last && items.includes(last)){ last.s*=f; if(cur===last){ box.style.fontSize=last.s*c.clientWidth/c.width+"px"; } }
  draw();
}
for(const [id,f] of [["plus",1.15],["minus",1/1.15]]){
  const b=document.getElementById(id);
  b.onpointerdown=e=>e.preventDefault();  // keeps the keyboard open
  b.onclick=()=>resize(f);
}
box.onblur=done;
box.onkeydown=e=>{ if(e.key==="Enter") box.blur(); };
document.getElementById("undo").onclick=()=>{ done(); items.pop(); draw(); };
document.getElementById("dl").onclick=()=>{
  done();
  c.toBlob(b=>{ const a=document.createElement("a"); a.href=URL.createObjectURL(b);
    a.download="filled_form.png"; document.body.appendChild(a); a.click(); a.remove(); });
};
img.onload=()=>{ c.width=img.width; c.height=img.height; draw(); };
img.src="data:image/png;base64,__IMG__";
</script>
"""


def tap_to_fill(filled_img):
    """Tap on the form, type, download PNG. All editing happens in the browser."""
    if isinstance(filled_img, (bytes, bytearray)):
        filled_img = Image.open(io.BytesIO(filled_img))
    elif not isinstance(filled_img, Image.Image):
        filled_img = Image.fromarray(filled_img)
    base = filled_img.convert("RGB")

    buf = io.BytesIO()
    base.save(buf, format="PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    components.html(HTML.replace("__IMG__", data), height=770, scrolling=True)
    return base  # the app's PDF button keeps working (auto-filled answers only)
