import base64, hashlib, io
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image

HTML = """
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Kalam&family=Caveat&family=Courier+Prime&family=Roboto+Slab&family=Mandali&family=Ramabhadra&display=swap">
<style>
#f{position:relative;margin-bottom:8px}
#fb,#fm div{padding:10px 16px;font-size:18px;background:#fff;color:#000;cursor:pointer}
#fb{border:1px solid #ccc;border-radius:12px}
#fm{display:none;position:absolute;z-index:2;border:1px solid #ccc;min-width:220px}
body{margin:0;font-family:sans-serif}
#w{position:relative;display:inline-block;max-width:100%}
canvas{display:block;max-width:100%;max-height:700px;touch-action:manipulation}
#box{position:absolute;display:none;transform:translateY(-50%);border:0;outline:0;padding:0;
 background:transparent;color:#000;caret-color:#007bff;font-family:sans-serif}
#dl{margin-top:8px;width:100%;padding:12px;border:0;border-radius:24px;background:#007bff;color:#fff;font-size:16px}
</style>
<div id="f"><button id="fb">Font: Normal ▾</button><div id="fm"></div></div>
<div id="w"><canvas id="c"></canvas><input id="box" enterkeyhint="enter" autocomplete="off"></div>
<button id="dl">Export</button>
<script>
const c=document.getElementById("c"),g=c.getContext("2d"),box=document.getElementById("box");
const img=new Image();let items=[],cur=null,font="sans-serif";
const fonts={"Normal":"sans-serif","Handwriting":"Kalam","Cursive":"Caveat","Typewriter":"Courier Prime",
 "Formal":"Roboto Slab","తెలుగు Mandali":"Mandali","తెలుగు Bold":"Ramabhadra"};
const fb=document.getElementById("fb"),fm=document.getElementById("fm");
const get=(st,k)=>{try{return JSON.parse(window[st].getItem(k))}catch(e){return null}};
const put=(st,k,v)=>{try{window[st].setItem(k,JSON.stringify(v))}catch(e){}};
const save=()=>put("sessionStorage","__KEY__",items.filter(t=>t===cur?box.value:t.text).map(t=>({x:t.x,y:t.y,text:t===cur?box.value:t.text})));
const css=(px,f)=>px+'px "'+f+'",sans-serif';
const plain=(px,f)=>f==="sans-serif"?px+"px sans-serif":css(px,f);
fb.onmousedown=fm.onmousedown=e=>e.preventDefault();
fb.onclick=()=>fm.style.display=fm.style.display==="block"?"none":"block";
for(const [name,f] of Object.entries(fonts)){
 const d=document.createElement("div");d.textContent=name+"  Abc 123";d.style.fontFamily=f;fm.appendChild(d);
 d.onclick=()=>{
  font=f;put("localStorage","tapfont",name);fm.style.display="none";fb.textContent="Font: "+name+" ▾";
  box.style.fontFamily=f;
  document.fonts.load(css(20,f),items.map(t=>t.text).join("")+box.value||"A").then(draw);
 };
}
function draw(){
 g.drawImage(img,0,0);g.textBaseline="middle";g.fillStyle="#000";
 items.forEach(t=>{if(t!==cur){g.font=plain(Math.round(c.width/40),font);g.fillText(t.text,t.x,t.y)}});
}
function done(){
 if(!cur)return;
 cur.text=box.value;
 if(cur.text)document.fonts.load(css(20,font),cur.text).then(draw);
 if(!cur.text)items=items.filter(t=>t!==cur);
 cur=null;box.style.display="none";draw();save();
}
c.onclick=e=>{
 done();
 const r=c.getBoundingClientRect(),k=c.width/r.width,s=c.width/40;
 const x=(e.clientX-r.left)*k,y=(e.clientY-r.top)*k;
 cur=items.find(t=>x>=t.x&&x<=t.x+g.measureText(t.text).width&&Math.abs(y-t.y)<s);
 if(!cur){cur={x:x,y:y,text:""};items.push(cur)}
 edit();
};
function edit(){
 const r=c.getBoundingClientRect(),k=c.width/r.width,s=c.width/40;
 box.value=cur.text;box.style.fontFamily=font;
 Object.assign(box.style,{display:"block",left:cur.x/k+"px",top:cur.y/k+"px",
  width:Math.max(20,r.width-cur.x/k)+"px",fontSize:s/k+"px"});
 draw();box.focus();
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
document.getElementById("dl").onclick=()=>{
 done();
 c.toBlob(b=>{const a=document.createElement("a");a.href=URL.createObjectURL(b);
  a.download="filled_form.png";document.body.appendChild(a);a.click();a.remove()});
};
img.onload=()=>{
 c.width=img.width;c.height=img.height;items=get("sessionStorage","__KEY__")||[];
 const n=get("localStorage","tapfont");
 if(fonts[n]){font=fonts[n];fb.textContent="Font: "+n+" ▾"}
 draw();document.fonts.load(css(20,font),items.map(t=>t.text).join("")||"A").then(draw);
};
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
    names = str(st.session_state.get("fields")) + str(base.size)
    key = "tap_" + hashlib.md5(names.encode()).hexdigest()
    components.html(HTML.replace("__KEY__", key).replace("__IMG__", data), height=830, scrolling=True)
    return base
