import {readDesign,build,simulate,componentSlots} from "./model.mjs?v=4";
import {MODEL} from "./flight-core.mjs";

function positive(n,max,label){
  if(!Number.isFinite(n)||n<=0||n>max) throw Error("Missing or invalid "+label);
  return n;
}

// Four equal tip masses and a centered rectangular remainder. SI internally.
function airframe(source,grams,thrust,x,y,width,length,motorG){
  const massKg=positive(grams,10000,"total mass (g)")/1000;
  const maxRotorN=positive(thrust,100,"static thrust per motor (N)");
  const tips=4*positive(motorG,1500,"motor mass (g)")/1000;
  if(tips>=massKg)throw Error("Motor mass exceeds available mass");
  const hover=massKg*MODEL.gravity/(4*maxRotorN);
  if(hover>1)throw Error("Insufficient static thrust for a hover start");
  const ix=tips*y*y+(massKg-tips)*width**2/12;
  const iy=tips*x*x+(massKg-tips)*length**2/12;
  return {...MODEL,source,massKg,maxRotorN,x,y,armM:Math.hypot(x,y),
    inertia:[ix,iy,ix+iy],hover,physical_validation:false};
}

export function fromDesign(raw){
  const p=readDesign(raw);
  if(p.type!=="quad")throw Error("Save a quad in the configurator first");
  const slots=componentSlots(p.type);
  const motor=slots.lift.options[p.components.lift];
  if(!motor)throw Error("Select lift motors in the configurator");
  const frame=build(p);
  const [x,y]=frame.rotors[0].map(mm=>Math.abs(mm)/1000);
  if(2*Math.min(x,y)<=p.values.prop*.0254)throw Error("Overlapping propeller discs");
  const width=p.values.bodyWidth/1000;
  return airframe({design:p,profiles:Object.entries(p.components).map(([k,v])=>slots[k].options[v])},
    simulate(p,frame).totalMass,p.inputs.thrust,x,y,width,width,motor.grams);
}

// designs/wren-4-v0.5/build.py and BOM.csv, fit revision v0.5.1.
// No thrust inferred from KV. The all-up mass includes every installed part.
export function wren(grams,motorG,thrust){
  if(grams<=183+4*motorG)throw Error("Include the 183 g pack, motors and remaining parts");
  const arm=.104/Math.sqrt(2);
  return airframe({revision:"Drone Small v0.5.1",motor:"DarwinFPV 1504 2300KV",motorG,
    prop:"Gemfan 4023",pack:"CNHL Black 4S 1500 mAh",grams,thrustN:thrust},
    grams,thrust,arm,arm,.066,.076,motorG);
}

// A curve represents the entire installed skid pair, never a single cell.
// Resolve the first stop inside each linear interval, including gravity work.
export function crush(kg,speed,points){
  positive(kg,10,"mass");positive(speed,200,"vertical speed");
  if(!Array.isArray(points)||points.length<2||points.length>5000||
    points.some((p,i)=>!Array.isArray(p)||p.length!==2||!p.every(Number.isFinite)||
      p[0]<0||p[0]>1000||p[1]<0||p[1]>1e7||(i&&p[0]<=points[i-1][0]))||
      points[0][0]!==0||points[0][1]!==0)throw Error("Start at 0,0 then increase mm with nonnegative force in N");
  const kineticJ=kg*speed**2/2,weight=kg*MODEL.gravity;
  let workJ=0,peakN=0,strokeM=0;
  const result=(stopped,residualJ)=>({kineticJ,workJ,peakN,strokeM,stopped,residualJ,physical_validation:false});
  for(let i=1;i<points.length;i++){
    const a=points[i-1][1],b=points[i][1],dx=(points[i][0]-points[i-1][0])/1000;
    const remaining=t=>kineticJ+weight*(strokeM+dx*t)-workJ-dx*t*(a+(b-a)*t/2);
    // A descending force can cross weight before the interval ends.
    const end=a>weight&&b<weight?(a-weight)/(a-b):1;
    if(remaining(end)<=0){
      let lo=0,hi=end;
      for(let j=0;j<50;j++){
        const mid=(lo+hi)/2;
        if(remaining(mid)>0)lo=mid;else hi=mid;
      }
      peakN=Math.max(peakN,a+(b-a)*hi);
      strokeM+=dx*hi;workJ=kineticJ+weight*strokeM;
      return result(true,0);
    }
    peakN=Math.max(peakN,b);workJ+=dx*(a+b)/2;strokeM+=dx;
  }
  return result(false,kineticJ+weight*strokeM-workJ);
}

// Repeatable, simulation-only stick sequence. The solver determines the path.
export function excursion(tick,hover){
  const t=tick/120,phase=t%4;
  const pulse=phase<.3?1:phase>=1&&phase<1.6?-1:phase>=2.3&&phase<2.6?1:0;
  return {throttle:t>=8?0:Math.min(1,hover*1.004),
    pitch:t<4?.28*pulse:0,roll:t>=4&&t<8?.28*pulse:0,yaw:0};
}
