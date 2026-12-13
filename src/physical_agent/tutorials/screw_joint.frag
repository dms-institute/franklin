#version 330
uniform vec2 size;
uniform float lift, offsetX, headZ, keyLift, turns, azimuth, elevation, span, targetZ, section;
uniform float pitch, screwLength, plate, insertDepth;
out vec4 frag;
const float TAU = 6.28318530718;
float sat(float x){return clamp(x,0.,1.);}
float cylinder(float r,float z,float halfH) {
    vec2 d=vec2(r,abs(z)-halfH);
    return min(max(d.x,d.y),0.)+length(max(d,0.));
}
float tab(vec3 p, float h, float bore) {
    vec2 d=abs(p.xy)-vec2(8.8,5.3);
    float outline=length(max(d,0.))+min(max(d.x,d.y),0.)-1.88;
    float body=cylinder(outline,p.z,h*.5-.32)-.32;
    float hole=bore-length(p.xy)+clamp(abs(p.z)-h*.5+.19,0.,.19)*.85;
    return max(max(body,hole),-p.y-section);
}
float hexagon(vec2 p){
    p=abs(p);
    return max(p.y,dot(p,vec2(.8660254,.5)));
}
vec2 nearer(vec2 a,float d,float id){return d<a.x?vec2(d,id):a;}
float thread(float z,float theta) {
    float u=abs(fract(z/pitch-theta/TAU+.5)-.5);
    return .34*clamp((u-.065)*2.7,0.,1.);
}
vec2 scene(vec3 p){
    float r=length(p.xy);
    float base=tab(p+vec3(0,0,3.5),7.,3.06);
    base=min(base,cylinder(r-3.2,p.z+6.45,.55));
    base=max(base,-p.y-section);
    vec2 hit=vec2(base,1.);
    hit=nearer(hit,tab(p-vec3(offsetX,0.,lift+.5*plate),plate,2.26),2.);
    {
        float theta=atan(p.y,p.x);
        float profile=thread(p.z,theta);
        float brass=cylinder(r-2.93,p.z+insertDepth*.5,insertDepth*.5-.10)-.10;
        brass=max(brass,(1.73+profile-r)*.55);
        hit=nearer(hit,max(brass,-p.y-section),3.);
        float z=p.z-headZ;
        float shaft=cylinder((r-1.99+(.34-profile))*.54,z+screwLength*.5,screwLength*.5);
        shaft=max(shaft,(r-1.58-(z+screwLength))*.65);
        hit=nearer(hit,shaft,4.);
        vec2 xy=mat2(cos(TAU*turns),sin(TAU*turns),-sin(TAU*turns),cos(TAU*turns))*p.xy;
        float head=cylinder(r-3.21,z-2.,1.74)-.26;
        head=max(head,min(1.535-hexagon(xy),z-1.8));
        hit=nearer(hit,head,5.);
        float tool=max(hexagon(xy)-1.485,abs(z-keyLift-6.9)-5.05);
        hit=nearer(hit,tool,6.);
    }
    vec2 axis=vec2(cos(-TAU*turns),sin(-TAU*turns));
    vec3 v=vec3(dot(p.xy,axis),dot(p.xy,vec2(-axis.y,axis.x)),p.z-headZ-keyLift-11.9);
    float grip=cylinder(length(v.yz)-1.38,v.x-4.3,4.5)-.16;
    float handle=cylinder(length(v.yz)-1.59,v.x-6.6,3.15)-.24;
    hit=nearer(hit,grip,6.);
    return nearer(hit,handle,7.);
}
vec3 normal(vec3 p){
    vec2 k=vec2(.005,-.005);
    return normalize(k.xyy*scene(p+k.xyy).x+k.yyx*scene(p+k.yyx).x+
                     k.yxy*scene(p+k.yxy).x+k.xxx*scene(p+k.xxx).x);
}
float shadow(vec3 p,vec3 light) {
    float s=1.,t=.12;
    for(int i=0;i<22;i++){
        float d=scene(p+t*light).x;
        s=min(s,2.5*d/t);
        t+=clamp(d,.055,2.);
        if(s<.015 || t>13.)break;
    }
    return sat(s);
}
vec3 render(vec2 uv) {
    vec3 right=vec3(cos(azimuth),sin(azimuth),0.);
    vec3 eye=vec3(sin(azimuth)*cos(elevation),-cos(azimuth)*cos(elevation),sin(elevation));
    vec3 up=cross(eye,right);
    vec3 origin=vec3(0,0,targetZ)+span*(uv.x*right+uv.y*up)+eye*49.;
    vec3 p; float t=0.; vec2 hit;
    vec3 paper=vec3(.935,.948,.945)-.025*uv.y;
    for(int i=0;i<145;i++){
        p=origin-eye*t;
        hit=scene(p);
        if(hit.x<.006 || t>92. || p.z< -7.01) break;
        t+=hit.x;
    }
    if(hit.x>.008 || t>92. || p.z< -7.01){
        vec2 floorXY=origin.xy-eye.xy*(origin.z+7.)/eye.z;
        vec2 d=max(abs(floorXY-vec2(.5,.8))-vec2(8.7,5.2),0.);
        float a=length(d);
        return paper*(1.-(.11*exp(-a*a*.036)+.19*exp(-a*a*.34))*(1.-sat((8.-section)*.125)*.65));
    }
    vec3 n=normal(p);
    vec3 light=normalize(vec3(-.55,-.55,1.));
    float oc=0.;
    for(int i=1;i<=5;i++){
        float h=.065*float(i*i);
        oc+=max(0.,h-scene(p+n*h).x)/h;
    }
    float ao=clamp(1.-.145*oc,.34,1.);
    float vis=shadow(p+n*.025,light);
    float diffuse=.43+.20*n.z+.46*sat(dot(n,light))*vis+.11*max(n.x,0.);
    vec3 col=hit.y==1.?vec3(.12,.235,.31):vec3(.025,.625,.59);
    if(hit.y==7.)col=vec3(1.,.415,.075);
    vec3 refl=reflect(-eye,n);
    if(hit.y>=3. && hit.y<=6.){
        vec3 metal=hit.y==3.?vec3(1.,.68,.255):vec3(.79,.84,.89);
        if(hit.y==6.)metal=vec3(.36,.405,.465);
        float softbox=pow(sat(1.-abs(refl.x+.43)*1.2),7.)+.65*pow(sat(1.-abs(refl.x-.78)),8.);
        float gloss=.53+.28*refl.z+.46*softbox+.12*refl.y;
        col=metal*(gloss+.2*diffuse)*(.72+.28*vis);
        if(hit.y==5. && abs(n.z)<.2 && length(p.xy)>3.38)
            col*=.92+.08*cos(90.*atan(p.y,p.x));
    } else {
        col*=diffuse;
        col+=.17*pow(1.-sat(dot(n,eye)),3.)+.19*pow(sat(dot(refl,light)),24.)*vis;
    }
    return col*ao;
}
void main(){
    vec2 uv=(gl_FragCoord.xy-size*vec2(.665,.5))/size.y;
    vec2 jitter=vec2(.23,.26)/size.y;
    frag=vec4(.5*(render(uv+jitter)+render(uv-jitter)),1.);
}
