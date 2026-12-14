import {FlightSim,renderCamera} from "./flight-core.mjs";
const $=id=>document.getElementById(id);
import {fromDesign,wren,crush,excursion} from "./flight-lab.mjs";
import {MODEL} from "./flight-core.mjs";
let sim=new FlightSim(), report=null;
const canvas=$("camera"),ctx=canvas.getContext("2d",{alpha:false});
const controls=["throttle","roll","pitch","yaw"];
const keys=new Set(), trace=[];
let scripted=false,running=false,last=0,accumulator=0,raf=0;
function paint(){
  const obs=sim.observe();
  drawTrack(obs);
  $("contact").textContent=obs.impact?"Last contact · "+obs.impact.normal_m_s.toFixed(3)+" m/s down · "+obs.impact.normal_J.toFixed(3)+" J normal energy":"No ground contact yet.";
  $("useContact").disabled=!obs.impact || obs.impact.up<.99;
  const frame=renderCamera(obs,canvas.width,canvas.height);
  const img=ctx.createImageData(frame.width,frame.height);
  for(let i=0,j=0;i<frame.pixels.length;i+=3,j+=4){
    img.data[j]=frame.pixels[i];img.data[j+1]=frame.pixels[i+1];img.data[j+2]=frame.pixels[i+2];img.data[j+3]=255;
  }
  ctx.putImageData(img,0,0);
  const [x,y,z]=obs.position_m;
  $("telemetry").textContent="Time "+obs.time_s.toFixed(1)+" s · XYZ "+[x,y,z].map(v=>v.toFixed(1)).join(", ")+" m · "+Math.hypot(...obs.velocity_m_s).toFixed(1)+" m/s";
  $("status").textContent=obs.done?obs.termination_reason:running?"Flying":"Paused";
  controls.forEach(k=>$(k+"-out").textContent=Number($(k).value).toFixed(2));
}
function getAction(){
  if(scripted)return excursion(sim.ticks,sim.model.hover??.5);
  const u=Object.fromEntries(controls.map(k=>[k,Number($(k).value)]));
  const k=(a,b)=>Number(keys.has(a))-Number(keys.has(b));
  u.throttle=Math.min(1,Math.max(0,u.throttle+0.22*k("w","s")));
  if(keys.has("a")||keys.has("d"))u.roll=0.5*k("a","d");
  if(keys.has("arrowup")||keys.has("arrowdown"))u.pitch=0.5*k("arrowup","arrowdown");
  if(keys.has("q")||keys.has("e"))u.yaw=0.5*k("q","e");
  return u;
}
function pause(){
  scripted=false;running=false;cancelAnimationFrame(raf);$("play").textContent="Start";paint();
}
function loop(now){
  if(!running)return;
  accumulator+=Math.min(0.1,(now-last)/1000);last=now;
  let changed=false;
  while(accumulator>=0.05&&!sim.done){
    const a=getAction();if(scripted)controls.forEach(k=>$(k).value=a[k]);const obs=sim.step(a,6);trace.push({action:a,observation:obs});accumulator-=0.05;changed=true;
  }
  if(changed)paint();
  if(sim.done){pause();return;}
  raf=requestAnimationFrame(loop);
}
$("play").addEventListener("click",()=>{
  if(running){pause();return;}
  if(sim.done)return;
  running=true;last=performance.now();accumulator=0;$("play").textContent="Pause";raf=requestAnimationFrame(loop);
});
$("reset").addEventListener("click",()=>{
  pause();const seed=Number($("seed").value);
  if(!Number.isInteger(seed)||seed<0||seed>2147483647){$("status").textContent="Invalid seed";return;}
  sim.reset(seed);trace.length=0;controls.forEach(k=>$(k).value=k==="throttle"?(sim.model.hover??.5):"0");paint();
});
$("record").addEventListener("click",()=>{
  const blob=new Blob([JSON.stringify({model:"franklin.drone_sim.v2",airframe:sim.model,impactStudy:report,seed:sim.seed,dt_s:1/120,steps_per_action:6,trace},null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="flight-trace.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
controls.forEach(k=>$(k).addEventListener("input",paint));
const valid=new Set(["w","s","a","d","q","e","arrowup","arrowdown"]);
window.addEventListener("keydown",e=>{if(running&&!["INPUT","BUTTON","TEXTAREA","SELECT"].includes(e.target.tagName)&&valid.has(e.key.toLowerCase())){e.preventDefault();keys.add(e.key.toLowerCase());}});
window.addEventListener("keyup",e=>keys.delete(e.key.toLowerCase()));
window.addEventListener("blur",()=>{keys.clear();if(running)pause();});
document.addEventListener("visibilitychange",()=>{if(document.hidden&&running)pause();});
// Oblique projection of the simulated trajectory and the four rotor centres.
function drawTrack(obs){
  const c=$("track").getContext("2d");
  c.clearRect(0,0,840,330);
  const path=trace.slice(-300).map(t=>t.observation.position_m);
  const pos=obs.position_m;
  const scale=130/Math.max(2,...path.map(p=>Math.hypot(...p)),Math.hypot(...pos));
  const project=([x,y,z])=>[420+scale*(x-y)*.85,180+scale*((x+y)*.32-z)];
  function line(a,b,color,width=1){
    c.beginPath();c.moveTo(...a);c.lineTo(...b);c.strokeStyle=color;c.lineWidth=width;c.stroke();
  }
  for(let i=-10;i<=10;i++){
    line(project([i,-10,0]),project([i,10,0]),"#24373e");
    line(project([-10,i,0]),project([10,i,0]),"#24373e");
  }
  path.slice(1).forEach((p,i)=>line(project(path[i]),project(p),"#86dcca",2));
  const centre=project(pos);
  line(project([pos[0],pos[1],0]),centre,"#84949a");
  const [w,x,y,z]=obs.attitude_wxyz;
  const m=sim.model, r=m.armM/Math.SQRT2;
  for(const a of [-1,1])for(const b of [-1,1]){
    const u=a*(m.x??r),v=b*(m.y??r);
    const d=[u*(1-2*(y*y+z*z))+2*v*(x*y-w*z),2*u*(x*y+w*z)+v*(1-2*(x*x+z*z)),2*u*(x*z-w*y)+2*v*(y*z+w*x)];
    const tip=project(pos.map((p,i)=>p+d[i]*26/(scale*m.armM)));
    line(centre,tip,"#e2ecee",4);
    c.beginPath();c.ellipse(...tip,9,4,0,0,2*Math.PI);c.fillStyle=a>0?"#ff984a":"#88b3bc";c.fill();
  }
  c.fillStyle="#c2d0d2";c.font="15px system-ui";
  c.fillText("Flight trail   /   1 m grid   /   aircraft enlarged",16,25);
}

function clearReport(){
  report=null;$("results").textContent="";$("demand").textContent="";
}
const curves=["Branching","Honeycomb","Re-entrant"].map(name=>{
  const label=document.createElement("label"),field=document.createElement("textarea");
  label.textContent=name;field.rows=5;field.placeholder="mm,N";field.oninput=clearReport;
  label.append(field);document.querySelector(".curves").append(label);
  return {name,field};
});
$("travel").oninput=$("speed").oninput=clearReport;
$("useContact").onclick=()=>{$("speed").value=sim.impact.normal_m_s;clearReport();};
$("compare").onclick=()=>{
  const speed=Number($("speed").value),kg=sim.model.massKg;
  clearReport();
  const mm=Number($("travel").value);
  if(!(speed>0&&speed<=200)||($("travel").value&&!(mm>0&&mm<=1000))){
    $("results").textContent="Check speed (0–200 m/s) and optional stroke (0–1000 mm).";return;
  }
  const kinetic=kg*speed**2/2;
  const mean=mm?kinetic/(mm/1000)+kg*sim.model.gravity:null;
  $("demand").textContent=kinetic.toFixed(3)+" J incoming"+(mean?" · "+mean.toFixed(1)+" N required mean force over "+mm+" mm":"");
  report={speed_m_s:speed,mass_kg:kg,stroke_mm:mm||null,required_mean_N:mean,curves:{}};
  $("results").textContent=curves.map(({name,field})=>{
    if(!field.value.trim())return name+" · missing curve";
    try{
      const points=field.value.trim().split(/\n/).map(line=>line.split(",").map(s=>s.trim()?Number(s):NaN));
      const r=crush(kg,speed,points);
      if(mm&&points.at(-1)[0]>mm)throw Error("Trim curve to available travel");
      report.curves[name]={points_mm_N:points,...r};
      return name+" · "+r.peakN.toFixed(1)+" N peak · "+r.workJ.toFixed(3)+" J work · "+
        (r.strokeM*1000).toFixed(2)+" mm · "+(r.stopped?"stops within curve":r.residualJ.toFixed(3)+" J remaining");
    }catch(e){return name+" · "+e.message;}
  }).join("\n");
};
let generation=0;
function pending(){
  generation++;
  $("projectFile").hidden=$("aircraft").value!=="file";
  pause();clearReport();
  $("wren").hidden=$("aircraft").value!=="wren";
  $("profile").textContent="Load the selection to start a new run.";
  for(const id of ["play","demo","compare","record","reset"])$(id).disabled=true;
}
$("projectFile").onchange=$("aircraft").onchange=pending;
$("wren").oninput=pending;
$("apply").onclick=async()=>{
  pending();
  try{
    const kind=$("aircraft").value;
    let imported;
    if(kind==="file"){
      const file=$("projectFile").files[0], request=generation;
      if(!file||file.size>65536)throw Error("Select a quad project JSON under 64 KiB");
      const data=await file.text();
      if(request!==generation)return;
      imported=fromDesign(JSON.parse(data));
    }
    const m=kind==="file"?imported:kind==="saved"?fromDesign(JSON.parse(localStorage.getItem("physide.drones.current.v1"))):
      kind==="wren"?wren(...["grams","motorG","thrustN"].map(id=>Number($(id).value))):MODEL;
    const seed=Number($("seed").value);
    sim=new FlightSim(seed,m);
    for(const id of ["play","demo","compare","record","reset"])$(id).disabled=false;
    $("reset").click();
    const parts=m.source?.profiles?.map(p=>p.name).join(" · ");
    $("profile").textContent=(parts?parts+"\n":"")+(1000*m.massKg).toFixed(1)+" g · "+
      m.maxRotorN+" N/rotor · "+(100*(m.hover??.5)).toFixed(1)+"% hover · estimated";
  }catch(e){$("profile").textContent=e.message;}
};
$("reset").addEventListener("click",clearReport);
$("apply").click();
$("demo").onclick=()=>{
  $("reset").click();
  if($("status").textContent==="Invalid seed")return;
  scripted=true;$("play").click();
};
