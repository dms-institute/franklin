// Local JSON-lines transport. No sockets, real flight-control interfaces or device access.
import {createInterface} from "node:readline";
import {FlightSim,renderCamera,DT,MODEL} from "./flight-core.mjs";
import {fromDesign} from "./flight-lab.mjs";
let sim=new FlightSim();
const rl=createInterface({input:process.stdin,crlfDelay:Infinity});
for await(const line of rl){
  let id=null;
  try{
    if(line.length>4096)throw new RangeError("request too large");
    const msg=JSON.parse(line);id=msg.id??null;
    if(msg.op==="info"){
      console.log(JSON.stringify({id,ok:true,dt_s:DT,model:sim.model,simulation_only:true}));
      continue;
    }
    let observation;
    if(msg.op==="reset"){
      sim=new FlightSim(msg.seed??42,msg.design===undefined?MODEL:fromDesign(msg.design));
      observation=sim.observe();
    }
    else if(msg.op==="step")observation=sim.step(msg.action,msg.steps??6);
    else if(msg.op==="observe")observation=sim.observe();
    else throw new Error("unknown op");
    const result={id,ok:true,observation};
    if(msg.camera!==false){
      const frame=renderCamera(observation,msg.width??160,msg.height??90);
      result.camera={width:frame.width,height:frame.height,format:frame.format,
        encoding:"base64",data:Buffer.from(frame.pixels).toString("base64")};
    }
    console.log(JSON.stringify(result));
  }catch(e){console.log(JSON.stringify({id,ok:false,error:String(e.message??e)}));}
}
