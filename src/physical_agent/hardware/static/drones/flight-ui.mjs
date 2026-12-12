import {FlightSim,renderCamera} from "./flight-core.mjs";
const $=id=>document.getElementById(id);
const sim=new FlightSim(),canvas=$("camera"),ctx=canvas.getContext("2d",{alpha:false});
const controls=["throttle","roll","pitch","yaw"];
const keys=new Set(), trace=[];
let running=false,last=0,accumulator=0,raf=0;
function paint(){
  const obs=sim.observe(), frame=renderCamera(obs,canvas.width,canvas.height);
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
  const u=Object.fromEntries(controls.map(k=>[k,Number($(k).value)]));
  const k=(a,b)=>Number(keys.has(a))-Number(keys.has(b));
  u.throttle=Math.min(1,Math.max(0,u.throttle+0.22*k("w","s")));
  if(keys.has("a")||keys.has("d"))u.roll=0.5*k("a","d");
  if(keys.has("arrowup")||keys.has("arrowdown"))u.pitch=0.5*k("arrowup","arrowdown");
  if(keys.has("q")||keys.has("e"))u.yaw=0.5*k("q","e");
  return u;
}
function pause(){
  running=false;cancelAnimationFrame(raf);$("play").textContent="Start";paint();
}
function loop(now){
  if(!running)return;
  accumulator+=Math.min(0.1,(now-last)/1000);last=now;
  let changed=false;
  while(accumulator>=0.05&&!sim.done){
    const a=getAction(),obs=sim.step(a,6);trace.push({action:a,observation:obs});accumulator-=0.05;changed=true;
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
  sim.reset(seed);trace.length=0;controls.forEach(k=>$(k).value=k==="throttle"?".5":"0");paint();
});
$("record").addEventListener("click",()=>{
  const blob=new Blob([JSON.stringify({model:"franklin.drone_sim.v1",seed:sim.seed,dt_s:1/120,steps_per_action:6,trace},null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download="flight-trace.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
controls.forEach(k=>$(k).addEventListener("input",paint));
const valid=new Set(["w","s","a","d","q","e","arrowup","arrowdown"]);
window.addEventListener("keydown",e=>{if(running&&!["INPUT","BUTTON","TEXTAREA"].includes(e.target.tagName)&&valid.has(e.key.toLowerCase())){e.preventDefault();keys.add(e.key.toLowerCase());}});
window.addEventListener("keyup",e=>keys.delete(e.key.toLowerCase()));
window.addEventListener("blur",()=>{keys.clear();if(running)pause();});
document.addEventListener("visibilitychange",()=>{if(document.hidden&&running)pause();});
paint();
