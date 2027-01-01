import base64, io
import streamlit.components.v1 as components
from PIL import Image

HTML = """
<style>
body{margin:0;font-family:sans-serif}
#w{position:relative;display:inline-block;max-width:100%}
canvas{display:block;max-width:100%;max-height:700px;touch-action:manipulation}
#box{position:absolute;display:none;transform:translateY(-50%);border:0;outline:0;padding:0;
 background:transparent;color:#000;caret-color:#007bff;font-family:sans-serif}
#dl{margin-top:8px;width:100%;padding:12px;border:0;border-radius:24px;background:#007bff;color:#fff;font-size:16px}
</style>
<div id="w"><canvas id="c"></canvas><input id="box" enterkeyhint="done" autocomplete="off"></div>
<button id="dl">Export</button>
<script>
const c=document.getElementById("c"),g=c.getContext("2d"),box=document.getElementById("box");
const img=new Image();let items=[],cur=null;
function draw(){
 g.drawImage(img,0,0);g.textBaseline="middle";g.fillStyle="#000";
 g.font=Math.round(c.width/40)+"px sans-serif";
 items.forEach(t=>{if(t!==cur)g.fillText(t.text,t.x,t.y)});
}
function done(){
 if(!cur)return;
 cur.text=box.value;
 if(!cur.text)items=items.filter(t=>t!==cur);
 cur=null;box.style.display="none";draw();
}
c.onclick=e=>{
 done();
 const r=c.getBoundingClientRect(),k=c.width/r.width,s=c.width/40;
 const x=(e.clientX-r.left)*k,y=(e.clientY-r.top)*k;
 cur=items.find(t=>x>=t.x&&x<=t.x+g.measureText(t.text).width&&Math.abs(y-t.y)<s);
 if(!cur){cur={x:x,y:y,text:""};items.push(cur)}
 box.value=cur.text;
 Object.assign(box.style,{display:"block",left:cur.x/k+"px",top:cur.y/k+"px",
  width:Math.max(20,r.width-cur.x/k)+"px",fontSize:s/k+"px"});
 draw();box.focus();
};
box.onblur=done;
box.onkeydown=e=>{if(e.key==="Enter")box.blur()};
document.getElementById("dl").onclick=()=>{
 done();
 c.toBlob(b=>{const a=document.createElement("a");a.href=URL.createObjectURL(b);
  a.download="filled_form.png";document.body.appendChild(a);a.click();a.remove()});
};
img.onload=()=>{c.width=img.width;c.height=img.height;draw()};
img.src="data:image/png;base64,__IMG__";
</script>
"""


def tap_to_fill(filled_img):
    if isinstance(filled_img, (bytes, bytearray)):
        filled_img = Image.open(io.BytesIO(filled_img))
    elif not isinstance(filled_img, Image.Image):
        filled_img = Image.fromarray(filled_img)
    base = filled_img.convert("RGB")
    buf = io.BytesIO()
    base.save(buf, format="PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    components.html(HTML.replace("__IMG__", data), height=770, scrolling=True)
    return base
