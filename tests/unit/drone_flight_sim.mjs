import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {FlightSim,renderCamera,MODEL} from "../../src/physical_agent/hardware/static/drones/flight-core.mjs";
const neutral={throttle:.5,roll:0,pitch:0,yaw:0};
const a=new FlightSim(7),b=new FlightSim(7);
for(let i=0;i<40;i++){a.step(neutral);b.step(neutral);}
assert.deepEqual(a.observe(),b.observe());
assert.ok(Math.abs(a.position[2]-1.2)<1e-9);
assert.ok(Math.abs(Math.hypot(...a.q)-1)<1e-10);
const obs=a.observe(), f=renderCamera(obs,64,36), g=renderCamera(b.observe(),64,36);
assert.equal(f.pixels.length,64*36*3);assert.deepEqual(f.pixels,g.pixels);
assert.notDeepEqual(f.pixels,renderCamera(new FlightSim(8).observe(),64,36).pixels);
a.step({...neutral,roll:.5},24);
assert.ok(a.q[1]>0);
assert.notDeepEqual(f.pixels,renderCamera(a.observe(),64,36).pixels);
const fall=new FlightSim();for(let i=0;i<200&&!fall.done;i++)fall.step({...neutral,throttle:0});
assert.ok(fall.position[2]>=MODEL.groundClearanceM);assert.equal(fall.done,true);
assert.equal(fall.reason,"ground_impact");
assert.throws(()=>a.step({...neutral,throttle:NaN}));assert.throws(()=>a.step(neutral,25));
assert.throws(()=>a.reset(-1));assert.throws(()=>renderCamera(obs,1000,50));
const runner=new URL("../../src/physical_agent/hardware/static/drones/flight-jsonl.mjs",import.meta.url);
const req=[{id:1,op:"reset",seed:7,width:64,height:36},{id:2,op:"step",action:neutral,camera:false},{id:3,op:"step",action:{...neutral,yaw:2}},{id:4,op:"observe",camera:false}];
const proc=spawnSync(process.execPath,[runner.pathname],{input:req.map(x=>JSON.stringify(x)).join("\n")+"\n",encoding:"utf8"});
assert.equal(proc.status,0,proc.stderr);
const res=proc.stdout.trim().split("\n").map(JSON.parse);
assert.equal(res.length,4);assert.equal(res[0].ok,true);assert.equal(Buffer.from(res[0].camera.data,"base64").length,64*36*3);
assert.equal(res[1].observation.tick,6);assert.equal(res[2].ok,false);assert.equal(res[3].observation.tick,6);
import {fromDesign,wren,crush,excursion} from "../../src/physical_agent/hardware/static/drones/flight-lab.mjs";
import {design,swap} from "../../src/physical_agent/hardware/static/drones/model.mjs";
const project=swap(design("quad"),"lift","sport");
project.inputs={mass:400,thrust:4};
const configured=fromDesign(project);
assert.equal(configured.massKg,.528);
assert.throws(()=>fromDesign(design("fixed")));
assert.throws(()=>fromDesign(swap(project,"pack","standard")));
const heavy=swap(project,"pack","standard");
heavy.inputs={mass:400,thrust:4};
assert.equal(fromDesign(heavy).massKg,.708);
assert.ok(fromDesign(heavy).hover>configured.hover);
assert.throws(()=>wren(400,10,0));
assert.throws(()=>wren(400,10,.5));
assert.throws(()=>wren(190,10,4));
const trial=wren(400,10,4); // synthetic inputs, no measured Wren flight
assert.equal(trial.source.revision,"Drone Small v0.5.1");
assert.equal(trial.armM,.104);
for(const model of [MODEL,configured,trial]){
  const run=new FlightSim(42,model);
  run.step({...neutral,throttle:model.hover??.5},24);
  assert.ok(Math.abs(run.position[2]-1.2)<1e-8);
  run.reset();
  let distance=0;
  while(!run.done){
    run.step(excursion(run.ticks,model.hover??.5));
    distance=Math.max(distance,Math.hypot(...run.position.slice(0,2)));
  }
  assert.ok(distance>.1);
  assert.equal(run.reason,"ground_impact");
  assert.equal(run.impact.normal_J,model.massKg*run.impact.normal_m_s**2/2);
  run.reset();assert.equal(run.impact,null);
}
const short=crush(1,2,[[0,0],[10,100]]);
assert.equal(short.workJ,.5);
assert.ok(Math.abs(short.residualJ-1.5981)<1e-9);
assert.equal(short.stopped,false);
const stop=crush(1,1,[[0,0],[20,400]]);
assert.ok(stop.stopped&&stop.peakN<400);
assert.ok(Math.abs(stop.workJ-10000*stop.strokeM**2)<1e-10);
for(const invalid of [[],[[0,0],[0,5]],[[0,0],[5,-1]],[[0,0],[1,NaN]]])
  assert.throws(()=>crush(1,1,invalid));
console.log("Drone flight and crush tests passed.");
