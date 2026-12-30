// Draws a room of recipes in real time, with no triangle models.
//
// Every piece is drawn as an empty box around the shape. Inside the box each
// pixel walks along its ray by the distance the recipe gives until it touches
// the surface, so the picture is exact at any zoom. Light is then worked out
// once per pixel from what was hit.

import { pieces, toShader, allWaves, write } from './shapes.js';

const FINE_ONLY = 0.0004; // waves lower than this only tilt the light, m
const DYN = new Set(['slide', 'hinge', 'free', 'robot', 'waves']);

// ------------------------------------------------------------------ maths
export const mul = (a, b) => { // column-major 4x4
  const o = new Float32Array(16);
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++)
    o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
  return o;
};
export function invert(m) {
  const a = Array.from({ length: 4 }, (_, r) => [0, 1, 2, 3].map(c => m[c * 4 + r]).concat([0, 1, 2, 3].map(c => +(c === r))));
  for (let i = 0; i < 4; i++) {
    let p = i; for (let r = i; r < 4; r++) if (Math.abs(a[r][i]) > Math.abs(a[p][i])) p = r;
    [a[i], a[p]] = [a[p], a[i]];
    const d = a[i][i]; for (let c = 0; c < 8; c++) a[i][c] /= d;
    for (let r = 0; r < 4; r++) if (r !== i) { const k = a[r][i]; for (let c = 0; c < 8; c++) a[r][c] -= k * a[i][c]; }
  }
  const o = new Float32Array(16);
  for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) o[c * 4 + r] = a[r][4 + c];
  return o;
}
const norm = v => { const l = Math.hypot(...v) || 1; return v.map(x => x / l); };
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
/** Placement rows [r|t] of a, then b inside it. */
export const chain = (a, b) => a.map(r => [0, 1, 2, 3].map(j => r[0] * b[0][j] + r[1] * b[1][j] + r[2] * b[2][j] + (j === 3 ? r[3] : 0)));
export const placed = (p, z = 0) => { const c = Math.cos(z), s = Math.sin(z); return [[c, -s, 0, p[0]], [s, c, 0, p[1]], [0, 0, 1, p[2]]]; };
export const fromQuat = (p, [w, x, y, z]) => [
  [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), p[0]],
  [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x), p[1]],
  [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y), p[2]]];
const mat4 = p => new Float32Array([p[0][0], p[1][0], p[2][0], 0, p[0][1], p[1][1], p[2][1], 0, p[0][2], p[1][2], p[2][2], 0, p[0][3], p[1][3], p[2][3], 1]);
const mat3 = p => new Float32Array([p[0][0], p[1][0], p[2][0], p[0][1], p[1][1], p[2][1], p[0][2], p[1][2], p[2][2]]);
const into = (p, v, w = 1) => { const d = [v[0] - w * p[0][3], v[1] - w * p[1][3], v[2] - w * p[2][3]]; return [0, 1, 2].map(j => p[0][j] * d[0] + p[1][j] * d[1] + p[2][j] * d[2]); };
const view = (eye, f, up) => { // looks along f
  const r = norm(cross(f, up)), u = cross(r, f);
  return new Float32Array([r[0], u[0], -f[0], 0, r[1], u[1], -f[1], 0, r[2], u[2], -f[2], 0, -dot(r, eye), -dot(u, eye), dot(f, eye), 1]);
};
const linear = hex => [1, 3, 5].map(i => { const v = parseInt(hex.slice(i, i + 2), 16) / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });

// ------------------------------------------------------------------ shaders
const HEAD = `#version 300 es
precision highp float; precision highp sampler3D; precision highp sampler2DShadow; precision highp samplerCube;
`;
const DEEP = HEAD.replace('precision highp float;', `#extension GL_EXT_conservative_depth : enable
precision highp float;`) + `
#ifdef GL_EXT_conservative_depth
layout(depth_greater) out float gl_FragDepth;
#endif
`;
const BOX_VS = HEAD + `
layout(location=0) in vec3 a; uniform mat4 M,V,VI; uniform vec3 lo,hi; uniform float inside; out vec3 lp; out vec3 wp;
void main(){
  if(inside>0.5){ // the eye is in the box: start from the near plane instead of a face
    vec2 q=a.xy*4.0-1.0; gl_Position=vec4(q,-1.0,1.0); if(a.z>0.5)gl_Position=vec4(2,2,2,1);
    vec4 w=VI*vec4(q,-1.0,1.0); wp=w.xyz/w.w;
    lp=transpose(mat3(M))*(wp-M[3].xyz);
  } else { lp=mix(lo,hi,a); vec4 w=M*vec4(lp,1.0); wp=w.xyz; gl_Position=V*w; }
}`;
const WALK = `
uniform vec4 C[NC]; uniform float tm; uniform vec3 lo,hi; float px;
float fade(float k){return clamp(1.7-k*px,0.0,1.0);}
#define SHAPES
float walk(vec3 o,vec3 d,float t,float cone,float grain){
  vec3 iv=1.0/d,a=(lo-o)*iv,b=(hi-o)*iv,n=min(a,b),f=max(a,b);
  t=max(t,max(n.x,max(n.y,n.z))); float e=min(f.x,min(f.y,f.z))+0.0005;
  px=max(cone*t,grain); float h=1.0;
  for(int i=0;i<STEPS;i++){
    h=march(o+d*t); if(h<px*0.35)return t; t+=h; if(t>e)return -1.0; px=max(cone*t,grain);
  }
  return h<px*3.0?t:-1.0;
}`;
const NOISE = `
uniform sampler2D noise; // four channels of smooth random numbers that tile
float hash(vec2 p){p=fract(p*vec2(.1031,.1030));p+=dot(p,p.yx+33.33);return fract((p.x+p.y)*p.x);}
`;
const MATERIALS = {
  plain: `alb=c1; vec2 u=lp.xy+lp.zz*vec2(.7,.3); vec4 g=texture(noise,u*1.7); alb*=0.96+0.08*g.x; rough=clamp(rough+0.10*(g.y-0.5),0.05,1.0);`,
  metal: `alb=c1; vec4 g=texture(noise,lp.yz*vec2(3.0,9.0)+lp.x*5.0); rough=clamp(rough+0.16*(g.y-0.5),0.08,1.0); alb*=0.93+0.1*g.x; cls=1.0;`,
  wood: `
    vec3 q=axis<0.5?lp.yzx:axis<1.5?lp.zxy:lp.xyz; q+=place*vec3(.37,.61,.83);
    vec4 g=texture(noise,vec2(q.z*0.35,q.x*0.9)+place.xy), s=0.6*texture(noise,vec2(q.z*0.21,q.x*13.0+q.y*11.0))+0.4*texture(noise,vec2(q.z*0.7,q.x*31.0+q.y*23.0));
    float r=length(vec2(q.x*0.9+0.10*(g.x-0.5)+0.02*sin(q.z*2.3+place.x*9.0),q.y+0.11+0.10*(g.y-0.5)));
    float w=r*620.0+4.0*(g.z-0.5); float fw=fwidth(w); float ring=0.5+0.5*sin(w)*clamp(2.4-fw,0.0,1.0); ring*=ring;
    alb=mix(c1,c2,clamp(ring*0.42+(s.x-0.5)*1.1+(g.w-0.5)*0.7+0.18,0.0,1.0)); rough+=0.16*(s.y-0.5);`,
  planks: `
    float row=floor(lp.y/0.142),off=hash(vec2(row,3.0))*1.9,len=1.45; vec2 id=vec2(row,floor((lp.x+off)/len));
    float h=hash(id+7.0),h2=hash(id*1.7+31.0);
    vec3 q=vec3(lp.y-(row+0.5)*0.142,0.05+h*0.2,lp.x+h2*13.0);
    vec4 g=texture(noise,vec2(q.z*0.30,q.x*0.9+h*7.0)),s=0.6*texture(noise,vec2(q.z*0.19,q.x*12.0+h*3.0))+0.4*texture(noise,vec2(q.z*0.7,q.x*29.0+h*5.0));
    float r=length(vec2(q.x*0.8+0.11*(g.x-0.5)+(h-0.5)*0.12,q.y+0.10*(g.y-0.5)));
    float w=r*560.0+5.0*(g.z-0.5),ring=0.5+0.5*sin(w)*clamp(2.4-fwidth(w),0.0,1.0); ring*=ring;
    alb=mix(c1,c2,clamp(ring*0.36+(s.x-0.5)*1.0+(g.w-0.5)*0.6+0.15,0.0,1.0))*(0.80+0.36*h2);
    float dy=0.071-abs(q.x),dx=(0.5-abs(fract((lp.x+off)/len)-0.5))*len,gap=min(dy,dx),edge=1.0-smoothstep(0.0006,0.0032+px,gap);
    float show=clamp(0.0032/px,0.0,1.0); alb*=1.0-0.62*edge*show; rough+=0.15*(s.y-0.5)+0.25*edge*show;
    if(n.z>0.5&&gap<0.0032)n=normalize(n+0.28*show*(dy<dx?vec3(0,sign(q.x),0):vec3(sign(fract((lp.x+off)/len)-0.5),0,0)));`,
  fabric: `
    vec4 g=texture(noise,(lp.xy+lp.zz*vec2(.31,.77))*3.1),s=texture(noise,(lp.xz+lp.yy*vec2(.9,.4))*41.0);
    alb=c1*(0.86+0.20*g.x+0.26*(s.x-0.5)); cls=2.0;`,
  stripes: `
    vec4 s=texture(noise,(lp.xz+lp.yy)*37.0); float v=lp.y+0.10+0.0012*sin(lp.z*900.0);
    float b=smoothstep(0.0012,0.0,abs(abs(v)-0.125)-0.026)+smoothstep(0.001,0.0,abs(abs(v)-0.082)-0.0045)+smoothstep(0.001,0.0,abs(abs(v)-0.168)-0.0045);
    alb=mix(c1,c2,clamp(b,0.0,1.0))*(0.84+0.32*s.x); cls=2.0;`,
  rug: `
    vec2 cell=0.0085*vec2(1.0),u=(floor(lp.xy/cell)+0.5)*cell,hs=size*0.5; vec4 s=texture(noise,lp.xy*23.0),g=texture(noise,lp.xy*0.8);
    vec2 e=hs-abs(u); float m=min(e.x,e.y); vec3 a=c1;
    float tri=abs(fract((e.x<e.y?u.y:u.x)/0.115)-0.5)*2.0;
    if(m<0.050)a=c2; else if(m<0.062)a=c1; else if(m<0.150)a=(m-0.062)/0.088<tri?c3:c1*0.92; else if(m<0.162)a=c2;
    else { vec2 d=vec2(u.x/0.46,u.y/0.40),f=abs(fract(d+0.5)-0.5); float k=f.x+f.y;
      a=k<0.10?c2:k<0.17?c1:k<0.25?c3:k<0.29?c1:k<0.335?mix(c2,c1,0.25):c1*0.97; }
    vec2 w=abs(fract(lp.xy/cell)-0.5); float deep=clamp(1.5-px/0.0014,0.0,1.0);
    alb=a*(0.80+0.30*s.x+0.16*(g.x-0.5))*(1.0-0.45*deep*smoothstep(0.30,0.72,w.x+w.y)); cls=2.0;`,
  leaf: `
    float v=abs(lp.y),l=lp.x*1.0-v*0.9; float rib=smoothstep(0.0024+px,0.0004,v),side=smoothstep(0.72,1.0,0.5+0.5*cos(l*430.0))*smoothstep(0.004,0.012,v);
    vec4 g=texture(noise,lp.xy*2.0+place.xy);
    alb=mix(c1,c2,clamp(rib*0.9+side*0.34*clamp(0.003/px,0.0,1.0)+(g.x-0.5)*0.55,0.0,1.0))*(0.84+0.3*g.y);
    n=normalize(n+vec3(0.10*sin(l*430.0)*clamp(0.003/px,0.0,1.0),0,0)); cls=3.0; amount=through;
    if(n.z<0.0){alb=mix(alb,c2,0.35);rough+=0.2;}`,
  glaze: `
    float a=atan(lp.y,lp.x),z=lp.z+0.0016*sin(a*3.0+0.6)+0.0010*sin(a*7.0+2.0)+0.0006*sin(a*17.0);
    vec4 s=texture(noise,vec2(a*0.9,lp.z*11.0)*1.6); float dip=smoothstep(0.0332,0.0326,z);
    alb=mix(c1,c2,dip); alb*=1.0-0.35*smoothstep(0.80,0.86,s.x)*(1.0-dip*0.6); alb=mix(alb,c2*0.8,0.5*smoothstep(0.0012,0.0,abs(z-0.0336)));`,
  painting: `
    vec2 u=lp.xz/size; vec4 g=texture(noise,lp.xz*vec2(5.0,9.0)),s=texture(noise,lp.xz*vec2(1.3,14.0));
    vec3 a=mix(vec3(.80,.55,.33),vec3(.62,.68,.66),smoothstep(-0.05,0.5,u.y)); a=mix(a,vec3(.93,.72,.44),smoothstep(0.075,0.070,length((u-vec2(.16,.17))*vec2(1.4,1.0))));
    vec3 h[4]; h[0]=vec3(.42,.50,.50);h[1]=vec3(.28,.38,.38);h[2]=vec3(.42,.35,.20);h[3]=vec3(.17,.20,.17);
    for(int i=0;i<4;i++){float f=float(i); float y=0.10-0.15*f+0.055*sin(u.x*(5.0+2.3*f)+f*2.1)+0.022*sin(u.x*(13.0+5.0*f)+f)+0.008*(g.x-0.5);
      a=mix(a,h[i]*(0.85+0.4*s.x),smoothstep(0.004,-0.004,u.y-y));}
    alb=a*(0.88+0.24*g.y); alb*=alb; n=normalize(n+0.10*vec3(g.x-0.5,0,s.x-0.5));`,
  glow: `alb=c1; cls=0.0; amount=1.0;`,
};
const PIECE_FS = kind => DEEP + WALK + NOISE + `
in vec3 lp; in vec3 wp; uniform vec3 eye,c1,c2,c3,place; uniform vec2 size; uniform mat4 M,V; uniform float cone,rough0,axis,through,sheen,lost;
layout(location=0) out vec4 g0; layout(location=1) out vec4 g1;
vec2 oct(vec3 n){n/=abs(n.x)+abs(n.y)+abs(n.z);vec2 p=n.xy;if(n.z<0.0)p=(1.0-abs(n.yx))*vec2(n.x>=0.0?1.0:-1.0,n.y>=0.0?1.0:-1.0);return p*0.5+0.5;}
void main(){
  vec3 d=lp-eye; float t0=length(d); d/=t0;
  float t=walk(eye,d,t0,cone,0.0); if(t<0.0)discard;
  vec3 p=eye+d*t; vec4 q=V*(M*vec4(p,1.0)); gl_FragDepth=clamp(q.z/q.w*0.5+0.5,gl_FragCoord.z,1.0);
  px=cone*t; float h=max(px*0.5,0.00012); const vec2 k=vec2(1,-1);
  vec3 n=normalize(k.xyy*fine(p+k.xyy*h)+k.yyx*fine(p+k.yyx*h)+k.yxy*fine(p+k.yxy*h)+k.xxx*fine(p+k.xxx*h));
  if(dot(n,d)>0.0)n=normalize(n-1.02*dot(n,d)*d);
  float rough=rough0,cls=0.0,amount=0.0; vec3 alb=c1;
  { vec3 lp=p; ${MATERIALS[kind]} }
  if(cls==2.0){amount=sheen; if(through>0.0){cls=3.0;amount=through;}}
  ${kind === 'glow' ? '' : `rough=sqrt(min(rough*rough+lost,1.0));`}
  g0=vec4(sqrt(clamp(alb,0.0,1.0)),rough); g1=vec4(oct(mat3(M)*n),amount,cls/3.0);
}`;
const SHADOW_FS = DEEP + WALK + `
in vec3 lp; in vec3 wp; uniform vec3 dir; uniform mat4 M,V; uniform float cone;
void main(){ vec3 d=normalize(dir),o=lp-d*0.001; float t=walk(o,d,0.0,0.0,cone); if(t<0.0)discard;
  gl_FragDepth=clamp((V*(M*vec4(o+d*t,1.0))).z*0.5+0.5,gl_FragCoord.z,1.0); }`;
const FULL_VS = HEAD + `out vec2 uv; void main(){vec2 p=vec2(gl_VertexID==1?3.0:-1.0,gl_VertexID==2?3.0:-1.0);uv=p*0.5+0.5;gl_Position=vec4(p,0,1);}`;
const COMMON = `
uniform sampler2D depth,g1t; uniform mat4 IV; uniform vec3 cam;
vec3 world(vec2 uv,float z){vec4 p=IV*vec4(vec3(uv,z)*2.0-1.0,1.0);return p.xyz/p.w;}
vec3 unoct(vec2 e){e=e*2.0-1.0;vec3 n=vec3(e,1.0-abs(e.x)-abs(e.y));float t=max(-n.z,0.0);n.x+=n.x>=0.0?-t:t;n.y+=n.y>=0.0?-t:t;return normalize(n);}
float ign(vec2 p){return fract(52.9829189*fract(dot(p,vec2(0.06711056,0.00583715))));}
`;
export const SKY = `
// What is outside the window. The light bake uses the same numbers.
vec3 sky(vec3 d){
  float s=max(dot(d,sun),0.0); vec3 c=mix(vec3(1.05,1.16,1.30),vec3(0.36,0.60,1.05),pow(clamp(d.z,0.0,1.0),0.55))*2.6;
  c+=vec3(1.0,.82,.58)*(1.6*pow(s,8.0)+4.0*pow(s,64.0));
  float a=atan(d.x,d.y),e=d.z/max(length(d.xy),1e-3);
  float hill=0.10+0.030*sin(a*3.1+1.0)+0.018*sin(a*7.3)+0.006*sin(a*23.0+2.0);
  float tree=0.02+0.050*sin(a*5.0+0.4)+0.036*sin(a*11.0+1.7)+0.016*sin(a*29.0)+0.010*sin(a*61.0+1.0)+0.006*sin(a*133.0);
  c=mix(c,vec3(.70,.86,.92)*1.7,smoothstep(0.012,-0.012,e-hill));
  float leafy=0.0,q=1.0,x=a*19.0,y=e*23.0; // rounded clumps: each layer of waves is turned and pushed by the last
  for(int i=0;i<5;i++){leafy+=q*sin(x+1.7*sin(y*0.8+float(i)))*sin(y+1.3*sin(x*0.7)); float u=x*1.55-y*1.10+1.3; y=x*1.10+y*1.55+2.1; x=u; q*=0.72;}
  c=mix(c,mix(vec3(.13,.21,.08),vec3(.42,.52,.22),clamp(0.42+0.30*leafy+2.2*(e-tree+0.09),0.0,1.0))*1.6,smoothstep(0.004,-0.004,e-tree-0.004*leafy));
  return mix(c,vec3(.36,.47,.19)*(1.45+0.10*leafy),smoothstep(-0.10,-0.115,e+0.004*sin(a*37.0)));
}`;
const AO_FS = HEAD + COMMON + `
in vec2 uv; out vec4 o; uniform vec2 res; uniform float frame,scale;
void main(){
  float z=texture(depth,uv).r; if(z>=1.0){o=vec4(1);return;}
  vec3 p=world(uv,z),n=unoct(texture(g1t,uv).xy); float dist=length(p-cam),R=0.34,r=scale*R/dist;
  float a=ign(gl_FragCoord.xy+5.588*frame)*6.2832,sum=0.0; float j=fract(ign(gl_FragCoord.yx+3.1)+frame*0.618);
  for(int i=0;i<AO_N;i++){float f=(float(i)+j)/float(AO_N); float rr=r*f*f+1.5/res.y; a+=2.39996;
    vec2 q=uv+rr*vec2(cos(a)*res.y/res.x,sin(a)); float zz=texture(depth,q).r; vec3 v=world(q,zz)-p; float l2=dot(v,v);
    sum+=max(dot(v,n)-0.003*dist,0.0)/(sqrt(l2)+1e-4)*clamp(1.0-l2/(R*R),0.0,1.0)*(0.4+f);}
  o=vec4(clamp(1.0-2.1*sum/float(AO_N),0.0,1.0),dist/20.0,0,1);
}`;
const LIGHT_FS = HEAD + COMMON + `
in vec2 uv; out vec4 o; uniform sampler2D g0t,ao,shadow; uniform sampler3D sr,sg,sb; uniform samplerCube env;
uniform vec3 sun,sunC,room,lamp,lampC; uniform mat4 SV; uniform float frame,texel,range,envOn,frames; uniform vec2 aoRes;
` + SKY + `
vec4 vol(sampler3D s,vec3 p,vec3 n){return texture(s,(p+vec3(PAD))/(room+vec3(2.0*PAD)));}
vec3 irr(vec3 p,vec3 n){vec4 q=vec4(1.0,n); vec3 c=vec3(dot(vol(sr,p,n),q),dot(vol(sg,p,n),q),dot(vol(sb,p,n),q)); return max(c,vec3(0.0));}
float shade(vec3 p,vec3 n,float j){
  vec4 s=SV*vec4(p+n*0.004,1.0); vec3 c=s.xyz*0.5+0.5; if(any(lessThan(c.xy,vec2(0.002)))||any(greaterThan(c.xy,vec2(0.998)))||c.z>1.0)return 0.0;
  float z=c.z-0.0006,b=0.0,m=0.0,a=j*6.2832; vec2 e=vec2(cos(a),sin(a));
  for(int i=0;i<5;i++){float f=sqrt((float(i)+0.5)/5.0); e=mat2(-0.7374,-0.6755,0.6755,-0.7374)*e; float d=texture(shadow,c.xy+e*f*texel*10.0).r; if(d<z){b+=d;m+=1.0;}}
  if(m<0.5)return 1.0; float w=clamp((z-b/m)*range*0.0075,texel*0.7,texel*22.0),l=0.0;
  for(int i=0;i<SUN_N;i++){float f=sqrt((float(i)+0.5)/float(SUN_N)); e=mat2(-0.7374,-0.6755,0.6755,-0.7374)*e; l+=step(z,texture(shadow,c.xy+e*f*w).r);}
  return l/float(SUN_N);
}
float ggx(float nh,float r){float a=r*r,d=(nh*a-nh)*nh+1.0;return a/(3.14159*d*d);}
void main(){
  float z=texture(depth,uv).r; vec3 far=world(uv,z),v=normalize(cam-far);
  if(z>=1.0){o=vec4(sky(-v),1);return;}
  vec4 a=texture(g0t,uv),b=texture(g1t,uv); vec3 alb=a.rgb*a.rgb,n=unoct(b.xy),p=far; float rough=max(a.a,0.06),amt=b.z,cls=floor(b.w*3.0+0.5);
  if(cls==0.0&&amt>0.5){o=vec4(alb*lampC*0.9,1);return;}
  float ca=0.0,cw=0.0,dist=length(p-cam); // smooth the half-size shade without crossing edges
  vec2 g=uv*aoRes-0.5,f0=floor(g),ff=g-f0;
  for(int i=0;i<4;i++){vec2 k=vec2(i&1,i>>1); vec4 s=texelFetch(ao,ivec2(clamp(f0+k,vec2(0),aoRes-1.0)),0); float w=mix(1.0-ff.x,ff.x,k.x)*mix(1.0-ff.y,ff.y,k.y)/(0.002+abs(s.g*20.0-dist)/dist); ca+=s.r*w;cw+=w;}
  float occ=cw>0.0?ca/cw:1.0; bool metal=cls==1.0;
  vec3 F0=metal?alb:vec3(0.04),dif=metal?vec3(0):alb; float nv=max(dot(n,v),1e-3);
  vec3 E=irr(p+n*0.05,n); vec3 multi=max(vec3(occ),((occ*(2.0404*alb-0.3324)-4.7951*alb+0.6417)*occ+(2.7552*alb+0.6903))*occ);
  vec3 c=dif*E*multi;
  float nl=dot(n,sun),j=ign(gl_FragCoord.xy+5.588*frame),sh=0.0; bool thin=cls==3.0;
  if(nl>0.0||thin)sh=shade(p,nl>0.0?n:-n,j);
  if(thin){c=mix(c,dif*irr(p-n*0.05,-n)*multi,amt*0.5); c+=amt*dif*vec3(1.0,1.0,0.75)*sunC*max(-nl,0.0)*sh*0.6;}
  if(nl>0.0&&sh>0.0){vec3 h=normalize(v+sun); float nh=max(dot(n,h),0.0),vh=max(dot(v,h),0.0),k=rough*rough*0.5+1e-3; vec3 F=F0+(1.0-F0)*pow(1.0-vh,5.0);
    c+=sunC*nl*sh*(dif*(1.0-F)+F*min(ggx(nh,rough),40.0)/(4.0*(nl*(1.0-k)+k)*(nv*(1.0-k)+k))*0.785);}
  vec3 r=reflect(-v,n); // the room's own picture, re-aimed as if painted on the walls
  vec3 iv=1.0/r,t1=(vec3(0)-p)*iv,t2=(room-p)*iv,tm=max(t1,t2); float t=max(min(tm.x,min(tm.y,tm.z)),0.0); vec3 q=p+r*t-room*vec3(.5,.5,.5);
  vec3 e=textureLod(env,q,rough*5.2).rgb; vec3 around=textureLod(env,n,6.0).rgb;
  float gain=clamp(dot(E,vec3(1))/max(dot(around,vec3(1)),0.05),0.15,1.6); e*=mix(1.0,gain,clamp(rough*2.2,0.0,1.0));
  vec4 kk=rough*vec4(-1,-.0275,-.572,.022)+vec4(1,.0425,1.04,-.04); float a4=min(kk.x*kk.x,exp2(-9.28*nv))*kk.x+kk.y; vec2 ab=vec2(-1.04,1.04)*a4+kk.zw;
  float so=clamp(pow(nv+occ,exp2(-16.0*rough-1.0))-1.0+occ,0.0,1.0);
  if(envOn>0.5&&cls!=2.0)c+=e*(F0*ab.x+ab.y)*so;
  vec3 L=lamp-p; float ld=dot(L,L); L/=sqrt(ld); float ll=dot(n,L); if(ll>0.0&&cls!=2.0){vec3 h=normalize(v+L); float rr=min(rough+0.036/sqrt(ld),1.0); c+=lampC*0.0041/ld*ll*F0*min(ggx(max(dot(n,h),0.0),rr),60.0)*0.25*occ;}
  if(cls==2.0)c+=dif*amt*pow(1.0-nv,3.0)*E*occ*1.5;
  o=vec4(c,1);
}`;
const TAA_FS = HEAD + COMMON + `
in vec2 uv; out vec4 o; uniform sampler2D cur,hist; uniform mat4 PV; uniform vec2 res,jit; uniform float reset;
vec3 enc(vec3 c){return c/(1.0+max(c.r,max(c.g,c.b)));} vec3 dec(vec3 c){return c/max(1.0-max(c.r,max(c.g,c.b)),1e-3);}
void main(){
  vec2 px=1.0/res,u=uv+jit*0.5; vec3 c=enc(texture(cur,u).rgb),lo=c,hi=c,m=c,m2=c*c; float zz=texture(depth,u).r; vec2 at=u;
  vec2 st=(floor(u*res)+0.5)*px; float ws=0.0; vec3 cs=vec3(0);
  for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){ vec2 q=st+vec2(x,y)*px; vec3 s=enc(texture(cur,q).rgb); vec2 dd=(q-u)*res; float w=exp(-2.0*dot(dd,dd)); cs+=s*w;ws+=w;
    lo=min(lo,s);hi=max(hi,s); if((x!=0)!=(y!=0)){float d=texture(depth,q).r; if(d<zz){zz=d;at=q;}} m+=s;m2+=s*s; }
  c=cs/ws; m/=10.0; vec3 sd=sqrt(max(m2/10.0-m*m,0.0)); lo=max(lo,m-1.4*sd);hi=min(hi,m+1.4*sd);
  vec4 p=PV*vec4(world(at,zz),1.0); vec2 h=p.xy/p.w*0.5+0.5+(u-at);
  if(reset>0.5||any(lessThan(h,vec2(0)))||any(greaterThan(h,vec2(1)))){o=vec4(dec(c),1);return;}
  // A sharper look-up than plain blending, so standing still does not soften the picture.
  vec2 hr=vec2(textureSize(hist,0)),s=h*hr,t1=floor(s-0.5)+0.5,f=s-t1; vec2 w0=f*(-0.5+f*(1.0-0.5*f)),w1=1.0+f*f*(-2.5+1.5*f),w2=f*(0.5+f*(2.0-1.5*f)),w3=f*f*(-0.5+0.5*f),w12=w1+w2;
  vec2 t0=(t1-1.0)/hr,t3=(t1+2.0)/hr,t12=(t1+w2/w12)/hr;
  vec4 g=vec4(enc(texture(hist,vec2(t12.x,t0.y)).rgb),1)*w12.x*w0.y+vec4(enc(texture(hist,vec2(t0.x,t12.y)).rgb),1)*w0.x*w12.y+vec4(enc(texture(hist,t12).rgb),1)*w12.x*w12.y+vec4(enc(texture(hist,vec2(t3.x,t12.y)).rgb),1)*w3.x*w12.y+vec4(enc(texture(hist,vec2(t12.x,t3.y)).rgb),1)*w12.x*w3.y;
  vec3 old=clamp(g.rgb/g.a,lo,hi); float move=length((h-uv)*hr);
  o=vec4(dec(mix(old,c,mix(0.07,0.16,clamp(move*0.3,0.0,1.0)))),1);
}`;
const DOWN_FS = HEAD + `in vec2 uv; out vec4 o; uniform sampler2D src; uniform float first; void main(){vec2 p=0.5/vec2(textureSize(src,0)); vec3 c=vec3(0); for(int i=0;i<4;i++){vec2 k=vec2(i&1,i>>1)*2.0-1.0; vec3 s=min(texture(src,uv+k*p*1.6).rgb,vec3(24)); c+=s;} c*=0.25; o=vec4(c,1);}`;
const FINAL_FS = HEAD + `
in vec2 uv; out vec4 o; uniform sampler2D src,b0,b1,b2; uniform float expo,frame;
vec3 tone(vec3 c){ // a film-like curve with a gentle shoulder
  const mat3 A=mat3(.842479062253094,.0784335999999992,.0792237451477643,.0423282422610123,.878468636469772,.0791661274605434,.0423756549057051,.0784336,.879142973793104);
  const mat3 B=mat3(1.19687900512017,-.0980208811401368,-.0990297440797205,-.0528968517574562,1.15190312990417,-.0989611768448433,-.0529716355144438,-.0980434501171241,1.15107367264116);
  c=clamp((log2(max(c*A,1e-7))+12.47393)/16.5,0.0,1.0); vec3 x=c*c,y=x*x; c=15.5*y*x-40.14*y*c+31.96*y-6.868*x*c+.4298*x+.1191*c-.00232;
  c=pow(max(c,0.0),vec3(1.12))*1.04; float l=dot(c,vec3(.2126,.7152,.0722)); return clamp((l+1.10*(c-l))*B,0.0,1.0);
}
void main(){ vec2 p=1.0/vec2(textureSize(src,0)); vec3 c=texture(src,uv).rgb; vec3 n=(texture(src,uv+vec2(p.x,0)).rgb+texture(src,uv-vec2(p.x,0)).rgb+texture(src,uv+vec2(0,p.y)).rgb+texture(src,uv-vec2(0,p.y)).rgb)*0.25;
  c=max(c+clamp((c-n)*0.35,-0.15*c-0.02,0.15*c+0.02),0.0); c=mix(c,(texture(b0,uv).rgb+texture(b1,uv).rgb+texture(b2,uv).rgb)/3.0,0.055);
  vec2 q=uv-0.5; c*=1.0-0.30*dot(q,q); c=tone(c*expo*vec3(0.93,1.0,1.12));
  o=vec4(c+(fract(52.9829189*fract(dot(gl_FragCoord.xy+frame,vec2(0.06711056,0.00583715))))-0.5)/170.0,1); }`;

// ------------------------------------------------------------------ engine
export class Engine {
  constructor(canvas, room, options = {}) {
    const gl = canvas.getContext('webgl2', { antialias: false, alpha: false, powerPreference: 'high-performance', preserveDrawingBuffer: !!options.keep });
    if (!gl) throw new Error('This page needs WebGL 2, which this browser or its graphics settings do not offer.');
    if (!gl.getExtension('EXT_color_buffer_float') || !gl.getExtension('OES_texture_float_linear')) throw new Error('This graphics chip cannot store the bright colours this page needs.');
    this.conservative = !!gl.getExtension('EXT_conservative_depth');
    this.parallel = gl.getExtension('KHR_parallel_shader_compile');
    this.timer = gl.getExtension('EXT_disjoint_timer_query_webgl2');
    Object.assign(this, { gl, canvas, room, frame: 0, time: 0, scale: options.scale || 1, steps: options.steps || 72, ao: options.ao || 7, sunN: options.sunN || 8, clothRate: options.clothRate ?? 15, exposure: 1.0, pose: {}, stats: {}, timings: {}, queries: [], hidden: new Set() });
    gl.disable(gl.DITHER); // or the surface labels get mixed up
    this.programs = new Map(); this.items = []; this.staticShadow = false; this.reset = true;
    this.box = this.buffer(); this.noise = this.makeNoise(); this.setLight(options.light);
    this.passes = { copy: this.link(FULL_VS, HEAD + 'in vec2 uv; uniform sampler2D src; void main(){gl_FragDepth=texture(src,uv).r;}'),
      ao: this.link(FULL_VS, AO_FS.replaceAll('AO_N', this.ao)), light: this.link(FULL_VS, LIGHT_FS.replaceAll('SUN_N', this.sunN).replaceAll('PAD', '0.0')),
      taa: this.link(FULL_VS, TAA_FS), down: this.link(FULL_VS, DOWN_FS), final: this.link(FULL_VS, FINAL_FS) };
    this.setRoom(room); this.makeShadow(options.shadow || 1536);
  }

  // -- shapes ----------------------------------------------------------
  /** Compile whatever is new in the room; called again after every edit. */
  setRoom(room) {
    this.room = room; const items = [], groups = new Map();
    for (const object of room.objects) for (const part of object.parts) for (const piece of pieces(part.recipe)) {
      const inputs = [];
      const text = toShader(piece.recipe, 'march', 'march', FINE_ONLY, inputs) + toShader(piece.recipe, 'fine', 'fine', 0, inputs);
      const lost = allWaves(piece.recipe), item = { object, part, piece, inputs, text, lost, live: !!object.live };
      items.push(item); const key = part.material.kind + text; item.key = key;
      if (!groups.has(key)) groups.set(key, []); groups.get(key).push(item);
    }
    for (const group of groups.values()) for (const item of group) {
      // One of a kind: write its numbers into the program, which is quicker to run.
      if (group.length === 1 && !item.live) {
        item.key += JSON.stringify(item.inputs); item.text = toShader(item.piece.recipe, 'march', 'march', FINE_ONLY) + toShader(item.piece.recipe, 'fine', 'fine', 0); item.inputs = [0];
      }
      item.program = this.shapeProgram(item);
      const n = Math.ceil(item.inputs.length / 4); item.C = new Float32Array(n * 4); item.C.set(item.inputs);
    }
    for (const it of items) this.describe(it);
    this.next = items;
  }
  /** Swap in the new room only when its programs are ready, so nothing flickers. */
  adopt(wait = false) {
    if (!this.next) return true;
    if (!wait && !this.items.length) return false;
    if (this.items.length && this.parallel) for (const it of this.next) for (const p of [it.program.draw, it.program.shadow]) {
      if (!p.done && !this.gl.getProgramParameter(p.p, this.parallel.COMPLETION_STATUS_KHR)) return false;
    }
    // Finish every program before drawing with any: some older drivers fail when the two are mixed.
    for (const it of this.next) { this.use(it.program.draw); this.use(it.program.shadow); }
    this.items = this.next; this.next = null; this.staticShadow = false; return true;
  }
  shapeProgram(item) {
    let p = this.programs.get(item.key);
    if (!p) {
      const n = Math.max(1, Math.ceil(item.inputs.length / 4)), fill = s => s.replace('#define SHAPES', item.text).replace('NC', n).replace('STEPS', this.steps);
      const kind = item.part.material.kind; if (!MATERIALS[kind]) throw new Error('Unknown material "' + kind + '".');
      p = { draw: this.link(BOX_VS, fill(PIECE_FS(kind))), shadow: this.link(BOX_VS, fill(SHADOW_FS)) };
      this.programs.set(item.key, p);
    }
    return p;
  }
  describe(it) {
    const m = it.part.material, [lo, hi] = it.piece.bounds;
    it.lo = lo.map(v => v - 0.0002); it.hi = hi.map(v => v + 0.0002);
    it.c1 = linear(m.colour); it.c2 = linear(m.dark || m.second || m.colour); it.c3 = linear(m.third || m.colour);
    it.axis = { x: 0, y: 1, z: 2 }[m.along || 'x']; it.moves = DYN.has(it.object.moves); it.size = m.size || [1, 1];
    it.seed = it.piece.place.map(r => r[3]); it.home = placed(it.object.at, it.object.turn);
  }
  place(it) { return chain(this.pose[it.object.id] || it.home, it.piece.place); }

  // -- plumbing --------------------------------------------------------
  link(vs, fs) {
    const gl = this.gl, p = gl.createProgram(), add = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); gl.attachShader(p, s); return s; };
    const a = add(gl.VERTEX_SHADER, vs), b = add(gl.FRAGMENT_SHADER, fs); gl.linkProgram(p); return { p, a, b, fs, u: null, done: false };
  }
  /** Wait until every drawing program is ready, reporting progress from 0 to 1. */
  async ready(tell = () => {}) {
    const gl = this.gl, all = [...Object.values(this.passes), ...[...this.programs.values()].flatMap(p => [p.draw, p.shadow])];
    for (let i = 0; i < all.length; i++) {
      while (this.parallel && !gl.getProgramParameter(all[i].p, this.parallel.COMPLETION_STATUS_KHR) && !gl.isContextLost()) await new Promise(r => setTimeout(r, 8));
      this.use(all[i]); tell((i + 1) / all.length);
    }
    this.adopt(true);
  }
  use(o) {
    const gl = this.gl;
    if (!o.done) {
      if (!gl.getProgramParameter(o.p, gl.LINK_STATUS)) throw new Error('A drawing program failed: ' + (gl.getShaderInfoLog(o.b) || gl.getShaderInfoLog(o.a) || gl.getProgramInfoLog(o.p)));
      o.u = {}; const n = gl.getProgramParameter(o.p, gl.ACTIVE_UNIFORMS);
      for (let i = 0; i < n; i++) { const name = gl.getActiveUniform(o.p, i).name.replace('[0]', ''); o.u[name] = gl.getUniformLocation(o.p, name); }
      o.done = true;
    }
    gl.useProgram(o.p); return o.u;
  }
  buffer() {
    const gl = this.gl, vao = gl.createVertexArray(), v = [], f = [[0, 4, 6, 2], [1, 3, 7, 5], [0, 1, 5, 4], [2, 6, 7, 3], [0, 2, 3, 1], [4, 5, 7, 6]];
    for (const q of f) for (const i of [q[0], q[1], q[2], q[0], q[2], q[3]]) v.push(i & 1, i >> 1 & 1, i >> 2 & 1);
    v.push(0, 0, 0, 1, 0, 0, 0, 1, 0); // the one large triangle used when the eye is inside a box
    gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(v), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0); gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0); gl.bindVertexArray(null); this.empty = gl.createVertexArray(); return vao;
  }
  texture(w, h, internal, format, type, filter, mips) {
    const gl = this.gl, t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.texStorage2D(gl.TEXTURE_2D, mips || 1, internal, w, h);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE); return t;
  }
  target(colours, depth) {
    const gl = this.gl, f = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, f);
    colours.forEach((t, i) => gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0 + i, gl.TEXTURE_2D, t, 0));
    if (depth) gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.TEXTURE_2D, depth, 0);
    gl.drawBuffers(colours.length ? colours.map((_, i) => gl.COLOR_ATTACHMENT0 + i) : [gl.NONE]);
    const s = gl.checkFramebufferStatus(gl.FRAMEBUFFER); if (s !== gl.FRAMEBUFFER_COMPLETE) throw new Error('A picture buffer could not be made (' + s + ').'); return f;
  }
  makeNoise() { // smooth tiling noise from sums of sines with whole-number waves, plus a little grain
    const gl = this.gl, n = 256, d = new Uint8Array(n * n * 4); let s = 12345; const rnd = () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296;
    for (let c = 0; c < 4; c++) {
      const v = new Float32Array(n * n);
      for (const [g, amp] of [[8, .5], [16, .28], [32, .18], [64, .12], [128, .08]]) {
        const grid = Float32Array.from({ length: g * g }, rnd), step = n / g;
        for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
          const fx = x / step, fy = y / step, ix = fx | 0, iy = fy | 0, u = fx - ix, w = fy - iy, a = u * u * (3 - 2 * u), b = w * w * (3 - 2 * w), at = (i, j) => grid[(j % g) * g + i % g];
          v[y * n + x] += amp * ((at(ix, iy) * (1 - a) + at(ix + 1, iy) * a) * (1 - b) + (at(ix, iy + 1) * (1 - a) + at(ix + 1, iy + 1) * a) * b);
        }
      }
      for (let i = 0; i < n * n; i++) d[i * 4 + c] = Math.max(0, Math.min(255, ((v[i] / 1.16 - 0.5) * 1.7 + 0.5) * 255));
    }
    const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, n, n, 0, gl.RGBA, gl.UNSIGNED_BYTE, d); gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); const an = gl.getExtension('EXT_texture_filter_anisotropic'); if (an) gl.texParameterf(gl.TEXTURE_2D, an.TEXTURE_MAX_ANISOTROPY_EXT, 4); return t;
  }
  /** The baked bounce light: for each point of a grid, brightness and its direction, per colour. */
  setLight(light) {
    const gl = this.gl;
    if (!light) { // a plain stand-in until a bake is supplied
      const s = [8, 8, 8], n = 512, one = k => { const d = new Float32Array(n * 4); for (let i = 0; i < n; i++) d.set([k, 0, k * .25, k * .3], i * 4); return d; };
      light = { size: s, data: [one(.42), one(.41), one(.40)] };
    }
    this.light = light.data.map(d => {
      const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_3D, t); gl.texStorage3D(gl.TEXTURE_3D, 1, gl.RGBA16F, ...light.size); gl.texSubImage3D(gl.TEXTURE_3D, 0, 0, 0, 0, ...light.size, gl.RGBA, gl.FLOAT, d);
      for (const [k, v] of [['MIN_FILTER', 'LINEAR'], ['MAG_FILTER', 'LINEAR'], ['WRAP_S', 'CLAMP_TO_EDGE'], ['WRAP_T', 'CLAMP_TO_EDGE'], ['WRAP_R', 'CLAMP_TO_EDGE']]) gl.texParameteri(gl.TEXTURE_3D, gl['TEXTURE_' + k], gl[v]);
      return t;
    });
    this.env = null;
  }
  resize(w, h) {
    const gl = this.gl; w = Math.max(16, Math.round(w)); h = Math.max(16, Math.round(h)); const rw = Math.round(w * this.scale), rh = Math.round(h * this.scale);
    if (this.size && this.size.join() === [w, h, rw, rh].join()) return;
    this.size = [w, h, rw, rh]; if (this.canvas.width !== w) this.canvas.width = w; if (this.canvas.height !== h) this.canvas.height = h;
    if (this.view) this.view.free(); this.view = this.makeView(rw, rh, w, h); this.reset = true;
  }
  makeView(w, h, W, H) {
    const gl = this.gl, N = gl.NEAREST, L = gl.LINEAR, made = [], tex = (...a) => { const t = this.texture(...a); made.push(t); return t; }, v = { w, h, W, H };
    v.depth = tex(w, h, gl.DEPTH_COMPONENT32F, 0, 0, N); v.g0 = tex(w, h, gl.RGBA8, 0, 0, N); v.g1 = tex(w, h, gl.RGB10_A2, 0, 0, N); v.gbuf = this.target([v.g0, v.g1], v.depth);
    v.aw = w + 1 >> 1; v.ah = h + 1 >> 1; v.ao = tex(v.aw, v.ah, gl.RG8, 0, 0, N); v.aof = this.target([v.ao]); v.hdr = tex(w, h, gl.R11F_G11F_B10F, 0, 0, L); v.hdrf = this.target([v.hdr]);
    if (W) { v.hist = [0, 1].map(() => { const t = tex(W, H, gl.RGBA16F, 0, 0, L); return { t, f: this.target([t]) }; }); v.bloom = [3, 4, 5].map(k => { const t = tex(Math.max(1, W >> k), Math.max(1, H >> k), gl.R11F_G11F_B10F, 0, 0, L); return { t, f: this.target([t]), w: Math.max(1, W >> k), h: Math.max(1, H >> k) }; }); }
    v.free = () => { made.forEach(t => gl.deleteTexture(t)); [v.gbuf, v.aof, v.hdrf, ...(v.hist || []).map(q => q.f), ...(v.bloom || []).map(q => q.f)].forEach(f => gl.deleteFramebuffer(f)); };
    return v;
  }
  makeShadow(n) {
    // The sun only ever arrives through the window, so the shadow picture covers just that beam.
    const gl = this.gl, [x0, x1, z0, z1] = this.room.window, y = this.room.size_m[1], s = this.sun = norm(this.room.sun.towards), f = s.map(v => -v), eye = [(x0 + x1) / 2, y, (z0 + z1) / 2];
    const V = view(eye, f, [0, 0, 1]); let X = 0, Y = 0;
    for (const x of [x0, x1]) for (const z of [z0, z1]) for (const q of [y, y + 0.14]) { const p = [x, q, z]; X = Math.max(X, Math.abs(V[0] * p[0] + V[4] * p[1] + V[8] * p[2] + V[12])); Y = Math.max(Y, Math.abs(V[1] * p[0] + V[5] * p[1] + V[9] * p[2] + V[13])); }
    X += .02; Y += .02; const near = -1.6, far = 5.2; this.sunRange = (far - near) / Math.max(X, Y) / 2;
    const P = new Float32Array([1 / X, 0, 0, 0, 0, 1 / Y, 0, 0, 0, 0, -2 / (far - near), 0, 0, 0, -(far + near) / (far - near), 1]);
    this.sunV = mul(P, V); this.sunN_ = n; this.sunTexel = 2 * Math.max(X, Y) / n; const mk = () => { const t = this.texture(n, n, gl.DEPTH_COMPONENT32F, 0, 0, gl.NEAREST); return { t, f: this.target([], t) }; };
    this.shadowStill = mk(); this.shadowAll = mk();
  }
  bind(unit, target, tex, loc) { const gl = this.gl; gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(target, tex); gl.uniform1i(loc, unit); }

  // -- drawing ---------------------------------------------------------
  draw(items, V, opts) {
    const gl = this.gl, { eye, dir, cone } = opts, VI = invert(V); gl.bindVertexArray(this.box); gl.enable(gl.CULL_FACE); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.depthFunc(gl.LESS);
    const list = [];
    for (const it of items) {
      if (this.hidden.has(it.object.id)) continue;
      const P = this.place(it), c = [0, 1, 2].map(i => (it.lo[i] + it.hi[i]) / 2), h = [0, 1, 2].map(i => (it.hi[i] - it.lo[i]) / 2), w = P.map(r => r[0] * c[0] + r[1] * c[1] + r[2] * c[2] + r[3]), R = Math.hypot(...h);
      let out = false; for (let k = 0; k < 6 && !out; k++) { const s = k & 1 ? -1 : 1, i = k >> 1, a = [0, 1, 2, 3].map(j => V[j * 4 + 3] + s * V[j * 4 + i]), l = Math.hypot(a[0], a[1], a[2]) || 1; if (a[0] * w[0] + a[1] * w[1] + a[2] * w[2] + a[3] < -R * l) out = true; }
      if (out) continue;
      let key = 0, e = null, inside = 0;
      if (eye) { e = into(P, eye); key = Math.hypot(...[0, 1, 2].map(i => Math.max(it.lo[i] - e[i], 0, e[i] - it.hi[i]))); inside = key < opts.near * 1.9 ? 1 : 0; }
      else key = dot(w, dir) - R;
      list.push({ it, P, e, key, inside });
    }
    list.sort((a, b) => a.key - b.key); this.stats.drawn = list.length; let last = null, u;
    for (const { it, P, e, inside } of list) {
      const o = eye ? it.program.draw : it.program.shadow, m = it.part.material;
      if (o !== last) { u = this.use(o); last = o; gl.uniformMatrix4fv(u.V, false, V); if (u.VI) gl.uniformMatrix4fv(u.VI, false, VI); gl.uniform1f(u.cone, cone); if (u.tm) gl.uniform1f(u.tm, this.time); if (u.noise) this.bind(0, gl.TEXTURE_2D, this.noise, u.noise); }
      gl.uniformMatrix4fv(u.M, false, mat4(P)); gl.uniform3fv(u.lo, it.lo); gl.uniform3fv(u.hi, it.hi); gl.uniform1f(u.inside, inside); if (u.C) gl.uniform4fv(u.C, it.C);
      if (eye) {
        gl.uniform3fv(u.eye, e); gl.uniform3fv(u.c1, it.c1); if (u.c2) gl.uniform3fv(u.c2, it.c2); if (u.c3) gl.uniform3fv(u.c3, it.c3); if (u.place) gl.uniform3fv(u.place, it.seed); if (u.size) gl.uniform2fv(u.size, it.size);
        gl.uniform1f(u.rough0, m.rough); if (u.axis) gl.uniform1f(u.axis, it.axis); if (u.through) gl.uniform1f(u.through, m.through || 0); if (u.sheen) gl.uniform1f(u.sheen, m.sheen || 0);
        if (u.lost) { // relief too fine for a pixel still scatters light: turn it into roughness
          const px = cone * Math.max(Math.hypot(...[0, 1, 2].map(i => Math.max(it.lo[i] - e[i], 0, e[i] - it.hi[i]))), .05); let s = 0; for (const [a, k] of it.lost) { const f = Math.min(1, Math.max(0, 1.7 - k * px)); s += a * a * k * k * (1 - f * f) * .25; } gl.uniform1f(u.lost, Math.min(s, .6)); }
      } else gl.uniform3fv(u.dir, into(P, dir, 0));
      if (inside) gl.drawArrays(gl.TRIANGLES, 36, 3); else gl.drawArrays(gl.TRIANGLES, 0, 36);
    }
    gl.bindVertexArray(this.empty); gl.disable(gl.CULL_FACE);
  }
  full(o, target, w, h) { const gl = this.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, target); gl.viewport(0, 0, w, h); gl.disable(gl.DEPTH_TEST); return this.use(o); }
  tri() { this.gl.drawArrays(this.gl.TRIANGLES, 0, 3); }
  clock(name, fn) {
    if (!this.timing || !this.timer) return fn(); const gl = this.gl, q = gl.createQuery(), T = this.timer;
    gl.beginQuery(T.TIME_ELAPSED_EXT, q); fn(); gl.endQuery(T.TIME_ELAPSED_EXT); this.queries.push({ q, name, frame: this.frame });
  }
  readTimers() {
    const gl = this.gl; if (!this.timer) return;
    while (this.queries.length && gl.getQueryParameter(this.queries[0].q, gl.QUERY_RESULT_AVAILABLE)) { const { q, name } = this.queries.shift(); if (!gl.getParameter(this.timer.GPU_DISJOINT_EXT)) (this.timings[name] ||= []).push(gl.getQueryParameter(q, gl.QUERY_RESULT) / 1e6); gl.deleteQuery(q); }
  }
  sunLight() { const s = this.room.sun; return s.colour.map(c => c * s.power); }
  shadows() {
    const gl = this.gl, n = this.sunN_, dir = this.sun.map(v => -v), opts = { dir, cone: this.sunTexel * .7 };
    const redraw = !this.staticShadow; if (redraw) { gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowStill.f); gl.viewport(0, 0, n, n); gl.depthMask(true); gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT); this.draw(this.items.filter(i => !i.moves), this.sunV, opts); this.staticShadow = true; }
    // Nothing moved since the last frame: the shadow picture is still right. Cloth is redrawn a few times a second.
    const now = this.time, cloth = this.clothRate ? Math.floor(now * this.clothRate) / this.clothRate : 0;
    const key = cloth + '|' + [...this.hidden] + JSON.stringify(this.pose); if (!redraw && key === this.shadowKey) return; this.shadowKey = key;
    // Copied by drawing: copying depth directly stops the graphics chip on some older Intel drivers.
    const u = this.full(this.passes.copy, this.shadowAll.f, n, n); this.bind(0, gl.TEXTURE_2D, this.shadowStill.t, u.src); gl.enable(gl.DEPTH_TEST); gl.depthMask(true); gl.depthFunc(gl.ALWAYS); gl.bindVertexArray(this.empty); this.tri(); gl.depthFunc(gl.LESS);
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.shadowAll.f); gl.viewport(0, 0, n, n); this.time = cloth; this.draw(this.items.filter(i => i.moves), this.sunV, opts); this.time = now;
  }
  gather(v, V, eye, fov) {
    const gl = this.gl; gl.bindFramebuffer(gl.FRAMEBUFFER, v.gbuf); gl.viewport(0, 0, v.w, v.h); gl.depthMask(true); gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT); this.draw(this.items, V, { eye, near: .04, cone: 2 * Math.tan(fov / 2) / v.h });
  }
  shade(v, V, eye, fov, IV) {
    const gl = this.gl;
    this.clock('soft shade', () => { const u = this.full(this.passes.ao, v.aof, v.aw, v.ah); this.bind(0, gl.TEXTURE_2D, v.depth, u.depth); this.bind(1, gl.TEXTURE_2D, v.g1, u.g1t); gl.uniformMatrix4fv(u.IV, false, IV); gl.uniform3fv(u.cam, eye); gl.uniform2f(u.res, v.aw, v.ah); gl.uniform1f(u.frame, this.frame % 64); gl.uniform1f(u.scale, .5 / Math.tan(fov / 2)); this.tri(); });
    this.clock('light', () => {
      const u = this.full(this.passes.light, v.hdrf, v.w, v.h); [['depth', v.depth], ['g0t', v.g0], ['g1t', v.g1], ['ao', v.ao], ['shadow', this.shadowAll.t]].forEach(([k, t], i) => this.bind(i, gl.TEXTURE_2D, t, u[k]));
      this.light.forEach((t, i) => this.bind(5 + i, gl.TEXTURE_3D, t, u[['sr', 'sg', 'sb'][i]])); this.bind(8, gl.TEXTURE_CUBE_MAP, this.env || this.blank(), u.env);
      gl.uniform1f(u.envOn, this.env ? 1 : 0); gl.uniformMatrix4fv(u.IV, false, IV); gl.uniformMatrix4fv(u.SV, false, this.sunV); gl.uniform3fv(u.cam, eye); gl.uniform3fv(u.sun, this.sun); gl.uniform3fv(u.sunC, this.sunLight()); gl.uniform3fv(u.room, this.room.size_m); gl.uniform3fv(u.lamp, this.room.lamp_at); gl.uniform3fv(u.lampC, [9, 6.2, 3.4]);
      gl.uniform1f(u.frame, this.frame % 64); gl.uniform1f(u.texel, 1 / this.sunN_); gl.uniform1f(u.range, this.sunRange); gl.uniform2f(u.aoRes, v.aw, v.ah); this.tri();
    });
  }
  blank() { const gl = this.gl; if (!this.blank_) { this.blank_ = gl.createTexture(); gl.bindTexture(gl.TEXTURE_CUBE_MAP, this.blank_); for (let i = 0; i < 6; i++) gl.texImage2D(gl.TEXTURE_CUBE_MAP_POSITIVE_X + i, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4)); gl.texParameteri(gl.TEXTURE_CUBE_MAP, gl.TEXTURE_MIN_FILTER, gl.NEAREST); } return this.blank_; }
  /** Photograph the room in six directions; shiny things reflect this. */
  makeEnv() {
    const gl = this.gl, n = 128, v = this.makeView(n, n), t = gl.createTexture(), c = this.room.size_m.map(q => q / 2), P = projection(Math.PI / 2, 1, .04, 30), faces = [[[1, 0, 0], [0, -1, 0]], [[-1, 0, 0], [0, -1, 0]], [[0, 1, 0], [0, 0, 1]], [[0, -1, 0], [0, 0, -1]], [[0, 0, 1], [0, -1, 0]], [[0, 0, -1], [0, -1, 0]]];
    gl.bindTexture(gl.TEXTURE_CUBE_MAP, t); gl.texStorage2D(gl.TEXTURE_CUBE_MAP, 8, gl.R11F_G11F_B10F, n, n);
    const f = gl.createFramebuffer(), copy = this.passes.down; this.hidden.add('lamp');
    faces.forEach(([d, up], i) => { const V = mul(P, view(c, d, up)); this.gather(v, V, c, Math.PI / 2); this.shade(v, V, c, Math.PI / 2, invert(V)); gl.bindFramebuffer(gl.FRAMEBUFFER, f); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_CUBE_MAP_POSITIVE_X + i, t, 0); const u = this.full(copy, f, n, n); this.bind(0, gl.TEXTURE_2D, v.hdr, u.src); this.tri(); });
    this.hidden.delete('lamp'); gl.bindTexture(gl.TEXTURE_CUBE_MAP, t); gl.generateMipmap(gl.TEXTURE_CUBE_MAP); gl.texParameteri(gl.TEXTURE_CUBE_MAP, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR); gl.texParameteri(gl.TEXTURE_CUBE_MAP, gl.TEXTURE_MAG_FILTER, gl.LINEAR); v.free(); gl.deleteFramebuffer(f); this.env = t;
  }
  /** One frame. camera = {at:[x,y,z], yaw, pitch, fov (vertical, radians)} */
  render(camera, time = 0) {
    const gl = this.gl, v = this.view; this.time = time; this.frame++; this.adopt(); this.readTimers();
    this.clock('sun shadows', () => this.shadows()); if (!this.env) { const keep = this.timing; this.timing = false; this.makeEnv(); this.makeEnv_ = true; this.timing = keep; }
    const f = [Math.cos(camera.pitch) * Math.cos(camera.yaw), Math.cos(camera.pitch) * Math.sin(camera.yaw), Math.sin(camera.pitch)], still = mul(projection(camera.fov, v.w / v.h, .04, 30), view(camera.at, f, [0, 0, 1]));
    const hal = (i, b) => { let r = 0, q = 1; while (i) { q /= b; r += q * (i % b); i = i / b | 0; } return r - .5; }, period = this.scale < .99 ? 16 : 8, jx = hal(this.frame % period + 1, 2) * 2 / v.w, jy = hal(this.frame % period + 1, 3) * 2 / v.h;
    const J = new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, jx, jy, 0, 1]), V = mul(J, still), IV = invert(V);
    this.clock('shapes', () => this.gather(v, V, camera.at, camera.fov)); this.shade(v, V, camera.at, camera.fov, IV);
    const [now, old] = this.frame & 1 ? v.hist : [v.hist[1], v.hist[0]];
    this.clock('smooth edges', () => { const u = this.full(this.passes.taa, now.f, v.W, v.H); this.bind(0, gl.TEXTURE_2D, v.hdr, u.cur); this.bind(1, gl.TEXTURE_2D, old.t, u.hist); this.bind(2, gl.TEXTURE_2D, v.depth, u.depth); gl.uniformMatrix4fv(u.IV, false, IV); gl.uniformMatrix4fv(u.PV, false, this.last || still); gl.uniform2f(u.res, v.w, v.h); gl.uniform2f(u.jit, jx, jy); gl.uniform1f(u.reset, this.reset ? 1 : 0); this.tri(); });
    this.last = still; this.reset = false;
    this.clock('finish', () => {
      let src = now.t; for (const b of v.bloom) { const u = this.full(this.passes.down, b.f, b.w, b.h); this.bind(0, gl.TEXTURE_2D, src, u.src); this.tri(); src = b.t; }
      const u = this.full(this.passes.final, null, v.W, v.H); [['src', now.t], ...v.bloom.map((b, i) => ['b' + i, b.t])].forEach(([k, t], i) => this.bind(i, gl.TEXTURE_2D, t, u[k])); gl.uniform1f(u.expo, this.exposure); gl.uniform1f(u.frame, this.frame % 97); this.tri();
    });
  }
}
export function projection(fov, aspect, near, far) { const f = 1 / Math.tan(fov / 2); return new Float32Array([f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) / (near - far), -1, 0, 0, 2 * far * near / (near - far), 0]); }
