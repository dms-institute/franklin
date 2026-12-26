"""The Bio viewer's one page: a reader for what ``server.py`` serves.

Everything shown comes from the API. The page computes nothing about the cell
itself, and a scale the registry reports as unavailable is greyed out with the
registry's own reason rather than hidden.
"""

from __future__ import annotations

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Franklin Bio</title>
<style>
:root{color-scheme:light dark;--bg:#fbfbfa;--fg:#1d1f21;--mute:#667;--line:#dcdcd8;--card:#fff;--hot:#0b6e5f}
@media(prefers-color-scheme:dark){:root{--bg:#151719;--fg:#e8e8e4;--mute:#9aa;--line:#33373a;--card:#1d2022;--hot:#5cc9b5}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px}
h1{font-size:22px;margin:0}h2{font-size:16px;margin:0 0 10px}
.mute{color:var(--mute)}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px;margin-top:16px}
button,input{font:inherit;color:inherit;background:transparent;border:1px solid var(--line);border-radius:6px;padding:6px 10px}
button{cursor:pointer}button:focus-visible,input:focus-visible{outline:2px solid var(--hot);outline-offset:1px}
button.scale[aria-pressed=true]{border-color:var(--hot);color:var(--hot)}
button.scale.missing{opacity:.45;border-style:dashed}
#scaleSwitcher,.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.row label{display:flex;gap:6px;align-items:center}input[type=number]{width:90px}
.stats{display:flex;flex-wrap:wrap;gap:28px}.stats b{display:block;font-size:22px;font-variant-numeric:tabular-nums}
.cols{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:16px}
@media(max-width:800px){.cols{grid-template-columns:1fr}}
.scroll{overflow:auto;max-height:440px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line)}
td.n{text-align:right;font-variant-numeric:tabular-nums}
tr.pick{cursor:pointer}tr.pick:hover,tr.on{background:color-mix(in srgb,var(--hot) 12%,transparent)}
svg{width:100%;height:auto;display:block}svg text{fill:currentColor;font-size:12px}
svg line{stroke:var(--mute)}svg rect{fill:var(--card);stroke:var(--hot)}svg circle{fill:var(--line)}
#error{color:#b3261e}[hidden]{display:none!important}
</style></head><body><main>
<h1>Franklin Bio</h1><div class="mute" id="organism">Loading the model…</div>
<div id="error" role="alert"></div>
<section><h2>Scale</h2><div id="scaleSwitcher" role="group" aria-label="Scale"></div>
<div id="scaleNote" class="mute" style="margin-top:8px"></div></section>
<section id="scaleGate" hidden></section>
<div id="cell">
<section><div class="stats" id="stats"></div></section>
<section><h2>Conditions</h2><form class="row" id="condition">
<label>Oxygen limit <input type="number" name="oxygen" min="0" step="any" value="1000"></label>
<label>Glucose limit <input type="number" name="glucose" min="0" step="any" value="10"></label>
<button>Apply</button></form>
<form class="row" id="knock" style="margin-top:10px"><label>Remove gene
<input name="gene" list="genes" autocomplete="off"></label><datalist id="genes"></datalist>
<button>Remove</button><span id="kos" class="row"></span></form></section>
<div class="cols">
<section><h2>Reactions</h2><input id="filter" placeholder="Filter by name, id or pathway" aria-label="Filter reactions" style="width:100%">
<div class="scroll"><table><thead><tr><th>Reaction</th><th>Pathway</th><th>Flux</th><th>Evidence</th></tr></thead><tbody id="rows"></tbody></table></div></section>
<section><h2 id="pickName">Pick a reaction</h2><div id="map"></div><div id="detail" class="mute"></div></section>
</div>
<section><h2>Analyses</h2><div class="row" id="analyses"></div><div id="analysis" class="scroll" style="margin-top:10px"></div></section>
</div>
<section><h2>Limits of this model</h2><ul id="notes" class="mute"></ul></section>
</main><script>
"use strict";
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
const words=s=>String(s).replaceAll("_"," ").toLowerCase();
const num=v=>typeof v==="number"?(Number.isInteger(v)?String(v):Number(v.toPrecision(4)).toString()):v;
let model=null,picked=null,scale="cell";const knockouts=new Set();

async function api(path,body){
  const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  const data=await r.json();if(!r.ok||data.error)throw new Error(data.error||"HTTP "+r.status);return data;
}
async function attempt(fn){$("error").textContent="";try{await fn()}catch(e){$("error").textContent=e.message}}

function showScale(registry){
  const box=$("scaleSwitcher");box.replaceChildren();
  for(const row of registry.scales){
    const b=el("button",words(row.layer),"scale"+(row.available?"":" missing"));
    b.type="button";b.setAttribute("aria-pressed",String(row.layer===scale));
    b.onclick=()=>{scale=row.layer;showScale(registry)};box.append(b);
  }
  const row=registry.scales.find(r=>r.layer===scale)||registry.scales[0];
  $("scaleNote").textContent=words(row.status)+(row.notes&&row.notes.length?" · "+[].concat(row.notes).join(" "):"");
  const gate=$("scaleGate");gate.hidden=row.available;$("cell").hidden=!row.available;
  gate.replaceChildren(el("h2","No "+words(row.layer)+" model here"),el("div",row.reason||"This scale is not available."));
}
function stat(label,value){const d=el("div");d.append(el("b",num(value)),el("span",label,"mute"));return d}

function show(){
  const p=model.pack;$("organism").textContent=p.organism+" · "+p.model_id;
  showScale(model.scales);
  $("stats").replaceChildren(
    stat("growth, per hour",model.feasible?model.growth:"infeasible"),
    stat("unmodified growth, per hour",model.wild_type_growth),
    stat("reactions",p.n_reactions),stat("metabolites",p.n_metabolites),stat("genes",p.n_genes),
    stat("weakest evidence",model.audit?words(model.audit.weakest_evidence):"not audited"));
  $("genes").replaceChildren(...model.genes.map(g=>{const o=el("option");o.value=g;return o}));
  $("kos").replaceChildren(...[...knockouts].map(g=>{const b=el("button","Restore "+g);b.type="button";
    b.onclick=()=>{knockouts.delete(g);attempt(load)};return b}));
  $("notes").replaceChildren(...[].concat(model.notes||[]).map(n=>el("li",n)));
  if(!picked){const top=model.network.nodes.filter(n=>n.kind==="reaction").sort((a,b)=>Math.abs(b.flux)-Math.abs(a.flux))[0];picked=top?top.id:null}
  rows();pick(picked);
}
function rows(){
  const q=$("filter").value.trim().toLowerCase();
  const list=model.network.nodes.filter(n=>n.kind==="reaction"&&(!q||(n.id+" "+n.name+" "+n.subsystem).toLowerCase().includes(q)));
  list.sort((a,b)=>Math.abs(b.flux)-Math.abs(a.flux));
  $("rows").replaceChildren(...list.map(n=>{const tr=el("tr",undefined,"pick"+(n.id===picked?" on":""));
    const name=el("td"),open=el("button",n.name||n.id);open.type="button";open.style.border="0";open.style.padding="0";open.style.textAlign="left";name.append(open);
    tr.append(name,el("td",n.subsystem),el("td",num(n.flux),"n"),el("td",words(n.evidence)));
    tr.onclick=()=>{pick(n.id);rows()};return tr}));
}
function svg(tag,attrs,text){const n=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const k in attrs)n.setAttribute(k,attrs[k]);if(text!==undefined)n.textContent=text;return n}
function pick(id){
  const node=model.network.nodes.find(n=>n.kind==="reaction"&&n.id===id);if(!node)return;picked=id;
  $("pickName").textContent=node.name||id;
  const names=new Map(model.network.nodes.map(n=>[n.id,n.name]));
  const links=model.network.edges.filter(e=>e.reaction===id);
  const left=links.filter(e=>e.target===id),right=links.filter(e=>e.source===id);
  const h=Math.max(left.length,right.length,1)*38+20,mid=h/2,pic=svg("svg",{viewBox:"0 0 460 "+h,role:"img","aria-label":"Inputs and outputs of "+(node.name||id)});
  const side=(list,x,anchor,edge)=>list.forEach((e,i)=>{const y=h*(i+1)/(list.length+1),m=e.source===id?e.target:e.source;
    pic.append(svg("line",{x1:x,y1:y,x2:edge,y2:mid,"stroke-width":Math.min(6,1+Math.abs(e.flux)/5)}),svg("circle",{cx:x,cy:y,r:5}),
      svg("text",{x:anchor==="start"?x-4:x+4,y:y-9,"text-anchor":anchor},num(Math.abs(e.coefficient))+" "+(names.get(m)||m)))});
  side(left,14,"start",180);side(right,446,"end",280);
  pic.append(svg("rect",{x:180,y:mid-15,width:100,height:30,rx:5}),svg("text",{x:230,y:mid+4,"text-anchor":"middle"},id));
  $("map").replaceChildren(pic);
  $("detail").textContent="Flux "+num(node.flux)+" within "+node.bounds.map(num).join(" to ")+(node.binding?" (at its limit)":"")+
    ". Evidence: "+words(node.evidence)+(node.borrowed_from?", borrowed from "+node.borrowed_from:"")+". Genes: "+(node.rule||"none listed")+".";
}
function table(value){
  if(Array.isArray(value)){
    if(!value.length)return el("span","none");
    if(typeof value[0]!=="object"||value[0]===null)return el("span",value.map(num).join(", "));
    const t=el("table"),keys=Object.keys(value[0]),head=el("tr");keys.forEach(k=>head.append(el("th",words(k))));t.append(head);
    value.forEach(v=>{const tr=el("tr");keys.forEach(k=>{const td=el("td");td.append(table(v[k]));tr.append(td)});t.append(tr)});return t}
  if(value&&typeof value==="object"){const t=el("table");
    for(const k in value){const tr=el("tr"),td=el("td");td.append(table(value[k]));tr.append(el("th",words(k)),td);t.append(tr)}return t}
  return el("span",value===null||value===undefined?"not available":String(num(value)));
}
for(const [route,label] of [["essentiality","Essential genes"],["coupled","Growth with protein cost"],["sensitivity","Sensitivity"],["variability","Flux variability"]]){
  const b=el("button",label);b.type="button";
  b.onclick=()=>attempt(async()=>{$("analysis").textContent="Working…";
    try{$("analysis").replaceChildren(table(await api("/api/"+route)))}catch(e){$("analysis").textContent="";throw e}});
  $("analyses").append(b);
}
async function load(){const q=new URLSearchParams();knockouts.forEach(g=>q.append("ko",g));
  model=await api("/api/model"+(knockouts.size?"?"+q:""));show()}
$("filter").oninput=rows;
$("condition").onsubmit=e=>{e.preventDefault();const f=new FormData(e.target);
  attempt(async()=>{await api("/api/condition",{oxygen:Number(f.get("oxygen")),glucose:Number(f.get("glucose"))});await load()})};
$("knock").onsubmit=e=>{e.preventDefault();const g=new FormData(e.target).get("gene").trim();
  attempt(async()=>{if(!model||!model.genes.includes(g))throw new Error("No gene called "+(g||"(blank)")+" in this model.");knockouts.add(g);e.target.reset();await load()})};
attempt(async()=>{showScale(await api("/api/scales"));await load()});
</script></body></html>
"""
