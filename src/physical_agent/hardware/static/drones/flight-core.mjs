// Deterministic, simulation-only quadrotor and procedural FPV camera.
// World: right-handed Z up, body +X forward, +Y left. SI units.
// Illustrative parameters, not a measured aircraft or flight-qualified model.
export const DT = 1/120;
export const MODEL = Object.freeze({massKg:0.8, armM:0.14, inertia:[0.009,0.009,0.016],
  gravity:9.81, motorLagS:0.07, maxRotorN:3.924, drag:0.22, yawArm:0.012,
  maxTimeS:120, boundsM:40, maxAltitudeM:20, groundClearanceM:0.09});
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v));
const add=(a,b)=>a.map((v,i)=>v+b[i]);
const scale=(a,s)=>a.map(v=>v*s);
const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const mag=a=>Math.hypot(...a);
function rotate(q,v){
  const u=q.slice(1), t=scale(cross(u,v),2);
  return add(v,add(scale(t,q[0]),cross(u,t)));
}
function integrateQuaternion(q,w,dt){
  const angle=mag(w)*dt;
  if(angle<1e-12)return q.slice();
  const axis=scale(w,1/mag(w)), c=Math.cos(angle/2), v=scale(axis,Math.sin(angle/2));
  const u=q.slice(1), p=add(add(scale(v,q[0]),scale(u,c)),cross(u,v));
  const out=[q[0]*c-u.reduce((sum,x,i)=>sum+x*v[i],0),...p];
  return scale(out,1/mag(out));
}
function boundedNumber(x,min,max,name){
  if(typeof x!=="number"||!Number.isFinite(x)||x<min||x>max)throw new RangeError(name+" out of range");
  return x;
}
function action(input){
  if(!input||typeof input!=="object"||Array.isArray(input))throw new TypeError("action must be an object");
  const keys=["throttle","roll","pitch","yaw"];
  if(Object.keys(input).some(k=>!keys.includes(k)))throw new TypeError("unknown action field");
  return {throttle:boundedNumber(input.throttle,0,1,"throttle"),
    roll:boundedNumber(input.roll,-1,1,"roll"),pitch:boundedNumber(input.pitch,-1,1,"pitch"),
    yaw:boundedNumber(input.yaw,-1,1,"yaw")};
}
export class FlightSim {
  constructor(seed=42,model=MODEL){this.model=model;this.reset(seed);}
  reset(seed=42){
    this.seed=boundedNumber(seed,0,2147483647,"seed");
    if(!Number.isInteger(seed))throw new RangeError("seed must be integer");
    this.position=[0,0,1.2];this.velocity=[0,0,0];this.q=[1,0,0,0];
    this.omega=[0,0,0];this.rotors=Array(4).fill(this.model.massKg*this.model.gravity/4);
    this.impact=null;this.ticks=0;this.done=false;this.reason=null;this.contacts=0;
    return this.observe();
  }
  // Fixed dt, four rotor forces and torques, body-frame Euler rotational dynamics.
  // Inputs are dimensionless requests to a simulated rate controller, not hardware commands.
  step(input,steps=6){
    const u=action(input);
    boundedNumber(steps,1,24,"steps");
    if(!Number.isInteger(steps))throw new RangeError("steps must be integer");
    if(this.done)return this.observe();
    const m=this.model, arm=m.armM/Math.sqrt(2), dx=m.x??arm, dy=m.y??arm;
    const motors=[[dx,dy,1],[-dx,dy,-1],[-dx,-dy,1],[dx,-dy,-1]];
    for(let k=0;k<steps&&!this.done;k++){
      const demand=[u.roll*2.0,u.pitch*2.0,u.yaw*1.7];
      const torques=demand.map((v,i)=>clamp((v-this.omega[i])*m.inertia[i]*9,-0.24,0.24));
      const thrust=u.throttle*m.maxRotorN;
      const motorCommands=motors.map(([x,y,spin])=>clamp(thrust+
        torques[0]*y/(4*dy*dy)-torques[1]*x/(4*dx*dx)+torques[2]*spin/(4*m.yawArm),0,m.maxRotorN));
      const lag=1-Math.exp(-DT/m.motorLagS);
      this.rotors=this.rotors.map((v,i)=>v+(motorCommands[i]-v)*lag);
      let tau=[0,0,0], total=0;
      motors.forEach(([x,y,spin],i)=>{
        const t=this.rotors[i];total+=t;tau=add(tau,[y*t,-x*t,spin*m.yawArm*t]);
      });
      const gyro=cross(this.omega,this.omega.map((v,i)=>v*m.inertia[i]));
      this.omega=this.omega.map((v,i)=>clamp(v+DT*(tau[i]-gyro[i]-0.003*v)/m.inertia[i],-20,20));
      this.q=integrateQuaternion(this.q,this.omega,DT);
      const force=rotate(this.q,[0,0,total]);
      const speed=mag(this.velocity);
      const acc=force.map((v,i)=>(v-m.drag*this.velocity[i]*(1+speed*0.08))/m.massKg-(i===2?m.gravity:0));
      this.velocity=add(this.velocity,scale(acc,DT));
      this.position=add(this.position,scale(this.velocity,DT));
      this.ticks++;
      if(this.position[2]<m.groundClearanceM){
        const impact=-this.velocity[2], up=rotate(this.q,[0,0,1])[2];
        if(impact>0.08){
          this.contacts++;
          this.impact={tick:this.ticks,normal_m_s:impact,normal_J:m.massKg*impact**2/2,up};
        }
        this.position[2]=m.groundClearanceM;
        this.velocity=[this.velocity[0]*0.93,this.velocity[1]*0.93,Math.max(0,this.velocity[2])];
        if(impact>2.5||up<0.65){this.done=true;this.reason="ground_impact";}
      }
      if(!this.done&&(Math.abs(this.position[0])>m.boundsM||Math.abs(this.position[1])>m.boundsM||this.position[2]>m.maxAltitudeM)){
        this.done=true;this.reason="scene_boundary";
      }
      if(!this.done&&this.ticks*DT>=m.maxTimeS){this.done=true;this.reason="time_limit";}
    }
    return this.observe();
  }
  observe(){
    return {seed:this.seed,tick:this.ticks,time_s:this.ticks*DT,
      position_m:this.position.slice(),velocity_m_s:this.velocity.slice(),
      attitude_wxyz:this.q.slice(),angular_velocity_body_rad_s:this.omega.slice(),
      rotor_thrust_n:this.rotors.slice(),impact:this.impact,ground_contacts:this.contacts,done:this.done,
      termination_reason:this.reason,physical_validation:false,fidelity:"estimated"};
  }
}
// Camera renderer is separate from physics, so an alternate renderer can use the
// identical pose/seed and replace only the pixels. A prompt/video generator is
// deliberately not required for deterministic closed-loop testing.
export class GrassScene {
  constructor(seed){this.seed=seed;}
  sample(x,y){
    const ix=Math.floor(x*3),iy=Math.floor(y*3);
    let h=Math.imul(ix,374761393)^Math.imul(iy,668265263)^this.seed;
    h=Math.imul(h^(h>>>13),1274126177);h=(h^(h>>>16))>>>0;
    const n=(h%31)-15;
    const grid=Math.abs(x-Math.round(x/5)*5)<0.035||Math.abs(y-Math.round(y/5)*5)<0.035;
    const r=Math.hypot(x,y);
    if(r<0.9&&r>0.77)return [224,221,188];
    if(grid)return [117,141,81];
    return [57+n,113+n,53+Math.round(n/2)];
  }
}
export function renderCamera(observation,width=160,height=90,scene=new GrassScene(observation.seed)){
  boundedNumber(width,16,320,"width");boundedNumber(height,16,240,"height");
  if(!Number.isInteger(width)||!Number.isInteger(height))throw new RangeError("camera dimensions must be integers");
  const out=new Uint8ClampedArray(width*height*3);
  const q=observation.attitude_wxyz, origin=add(observation.position_m,rotate(q,[0.06,0,0.015]));
  // Horizontal FOV 90 degrees, camera tilted 10 degrees down.
  const a=Math.PI/18, c=Math.cos(a), s=Math.sin(a);
  const forward=rotate(q,[c,0,-s]), right=rotate(q,[0,-1,0]), up=rotate(q,[s,0,c]);
  for(let j=0;j<height;j++)for(let i=0;i<width;i++){
    const x=(2*(i+0.5)/width-1),y=(1-2*(j+0.5)/height)*height/width;
    const dz=forward[2]+right[2]*x+up[2]*y;
    const dx=forward[0]+right[0]*x+up[0]*y,dy=forward[1]+right[1]*x+up[1]*y;
    let rgb;
    if(dz>=-0.0001){
      const sky=clamp(dz/Math.hypot(dx,dy,dz),0,1);
      rgb=[Math.round(192-88*sky),Math.round(221-48*sky),Math.round(240-14*sky)];
    }else{
      const t=-origin[2]/dz, px=origin[0]+dx*t,py=origin[1]+dy*t;
      const fog=clamp((Math.hypot(dx,dy,dz)*t-20)/100,0,1);
      rgb=scene.sample(px,py).map((v,k)=>Math.round(v*(1-fog)+[188,207,174][k]*fog));
    }
    out.set(rgb,(j*width+i)*3);
  }
  return {width,height,format:"rgb8",pixels:out};
}
