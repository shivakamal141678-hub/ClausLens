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
#box{position:absolute;display:none;width:2px;height:20px;opacity:0;border:0;padding:0;resize:none;pointer-events:none;font-size:16px}
#dl{margin-top:8px;width:100%;padding:12px;border:0;border-radius:24px;background:#007bff;color:#fff;font-size:16px}
#clr{margin-top:8px;width:100%;padding:12px;border:1px solid #ccc;border-radius:24px;background:#fff;color:#000;font-size:16px;cursor:pointer}
</style>
<div id="f"><button id="fb">Font: Normal ▾</button><div id="fm"></div></div>
<div id="w"><canvas id="c"></canvas><textarea id="box" enterkeyhint="enter" autocomplete="off"></textarea></div>
<button id="dl">Export</button><button id="clr">Clear text</button>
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
let px=null;
let on=true;setInterval(()=>{if(cur){on=!on;draw()}},530);
const dark=(x,y)=>{const i=(y*c.width+x)*4;return px[i]*.3+px[i+1]*.59+px[i+2]*.11<170};
// is there a horizontal line on row y, starting at x?
function row(x,y){
 const end=Math.min(c.width,x+40);let n=0;
 for(let i=x;i<end;i++)if(dark(i,y))n++;
 return n>=(end-x)*.95;
}
function edge(x,y,step){
 for(let r=y;r>0&&r<c.height-1;r+=step)if(row(x,r))return r-step;
 return step<0?0:c.height;
}
// first vertical line to the right, as tall as the text
const NL=String.fromCharCode(10),seen=new Map();
function border(x,y,h){
 const k=x+","+Math.round(y)+","+h;
 if(!seen.has(k))seen.set(k,findBorder(x,y,h));
 return seen.get(k);
}
function findBorder(x,y,h){
 const y0=Math.max(0,Math.round(y-h*.6)),y1=Math.min(c.height,Math.round(y+h*.6));
 const h0=Math.max(0,Math.round(y-h*.5)),h1=Math.min(c.height,Math.round(y+h*.5)),run=[];
 for(let col=x+3;col<c.width-1;col++){
  // also stop where another box's top or bottom line would cross the text
  for(let r=h0;r<h1;r++){
   run[r]=dark(col,r)?(run[r]||0)+1:0;
   if(run[r]>=30)return col-35;
  }
  let n=0;
  for(let r=y0;r<y1;r++)if(dark(col-1,r)||dark(col,r)||dark(col+1,r))n++;
  if(n>=(y1-y0)*.95)return col-5;
 }
 return c.width-8;
}
const seg=window.Intl&&Intl.Segmenter?new Intl.Segmenter():null;
const chars=v=>seg?Array.from(seg.segment(v),o=>o.segment):Array.from(v);
function wrapAt(t,text,s,y0){
 g.font=plain(s,font);
 const out=[],room=()=>{
  const r=border(Math.round(t.x),y0+out.length*s*1.2,s);
  return (t.w?Math.min(r,t.x+t.w):r)-t.x;
 };
 let line="",start=0,max=room();
 for(const ch of chars(text)){
  if(ch.includes(NL)){out.push({text:line,start});start+=line.length+ch.length;line="";max=room();continue}
  if(!line||g.measureText(line+ch).width<=max){line+=ch;continue}
  const cut=line.lastIndexOf(" ");
  if(ch===" "){out.push({text:line,start});start+=line.length+1;line=""}
  else if(cut>0){out.push({text:line.slice(0,cut),start});start+=cut+1;line=line.slice(cut+1)+ch}
  else{out.push({text:line,start});start+=line.length;line=ch}
  max=room();
 }
 out.push({text:line,start});
 return out;
}
// use the room in the box first, then shrink until the text fits
function layout(t,text){
 const x=Math.round(t.x),y=Math.round(t.y);
 if(t.top===undefined){t.top=edge(x,y,-1);t.bottom=edge(x,y,1)}
 const first=Math.max(7,Math.min(size(t),Math.floor((t.bottom-t.top)*.7)));
 for(let s=first;;s--){
  const low=t.top+s/2+1,high=t.bottom-s/2-1;
  let cy=Math.max(low,Math.min(t.y,high)),lines=wrapAt(t,text,s,cy);
  cy=Math.max(low,Math.min(cy,high-(lines.length-1)*s*1.2));
  lines=wrapAt(t,text,s,cy);
  if(cy+(lines.length-1)*s*1.2<=high+1||s<=7){t.fs=s;t.cy=cy;return lines}
 }
}
function draw(){
 g.drawImage(img,0,0);g.textBaseline="middle";g.fillStyle="#000";
 for(const t of items){
  const lines=layout(t,t===cur?box.value:t.text);
  g.font=plain(t.fs,font);g.fillStyle="#000";
  lines.forEach((l,i)=>g.fillText(l.text,t.x,t.cy+i*t.fs*1.2));
  if(t===cur){
   const at=box.selectionStart;let i=lines.length-1;
   while(i>0&&lines[i].start>at)i--;
   g.fillStyle=on?"#007bff":"transparent";
   g.fillRect(t.x+g.measureText(lines[i].text.slice(0,at-lines[i].start)).width,t.cy+i*t.fs*1.2-t.fs/2,2,t.fs);
  }
 }
}
function done(){
 if(!cur)return;
 cur.text=box.value;
 if(!cur.text&&cur.o===undefined)items=items.filter(t=>t!==cur);
 cur=null;box.style.display="none";draw();load();
}
function edit(){
 const k=c.width/c.getBoundingClientRect().width;
 on=true;box.value=cur.text;
 Object.assign(box.style,{display:"block",left:cur.x/k+"px",top:cur.y/k+"px"});
 box.focus({preventScroll:true});draw();
}
c.onclick=e=>{
 done();
 const r=c.getBoundingClientRect(),k=c.width/r.width,s=Math.round(c.width/40);
 const x=Math.round((e.clientX-r.left)*k);let y=Math.round((e.clientY-r.top)*k);
 cur=[...items].reverse().find(t=>{const n=layout(t,t.text).length;
  return x>=t.x-4&&x<=border(Math.round(t.x),t.cy,t.fs)&&y>=t.cy-t.fs/2&&y<=t.cy+(n-.5)*t.fs*1.2});
 if(!cur){
  // a tap on or very near a line moves just off it, to the side that was tapped
  for(let d=0;d<s*.5;d++){
   if(y+d<c.height&&row(x,y+d)){y=Math.round(y+d-s*.6);break}
   if(y-d>0&&row(x,y-d)){y=Math.round(y-d+s*.6);break}
  }
  cur={x:x,y:y,text:""};items.push(cur);
 }
 edit();
};
box.onblur=done;
box.oninput=()=>{on=true;draw();load()};
box.onkeyup=()=>{if(cur)draw()};
box.onkeydown=e=>{
 if(e.key!=="Enter"||e.shiftKey)return;
 e.preventDefault();
 const x=cur.x,y=Math.round(cur.cy+(layout(cur,box.value).length-1)*cur.fs*1.2+c.width/40*1.6);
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
 put("localStorage","__KEY__",items.map(t=>({i:t.i,o:t.o,x:t.x,y:t.y,text:t.text})));
 c.toBlob(b=>{const a=document.createElement("a");a.href=URL.createObjectURL(b);
  a.download="filled_form.png";document.body.appendChild(a);a.click();a.remove()});
};
document.getElementById("clr").onclick=()=>{
 done();items=AUTO.map(a=>({...a,o:a.text}));put("localStorage","__KEY__",[]);draw();
};
img.onload=()=>{
 c.width=img.width;c.height=img.height;items=AUTO.map(a=>({...a,o:a.text}));
 for(const e of get("localStorage","__KEY__")||[]){
  if(e.i===undefined){items.push({x:e.x,y:e.y,text:e.text});continue}
  const t=items.find(t=>t.i===e.i);
  if(t&&t.o===e.o)t.text=e.text;
 }
 const n=get("localStorage","tapfont");
 if(fonts[n]){font=fonts[n];fb.textContent="Font: "+n+" ▾"}
 g.drawImage(img,0,0);px=g.getImageData(0,0,c.width,c.height).data;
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
