// SPDX-License-Identifier: Apache-2.0
// Franklin Light: the renderer that DMSI projects share. Solids are functions, not triangles, and light is traced between them.
// Surfaces that only exist as triangles, such as parts from a CAD kernel, are traced in the same scene with their true normals.
// Load it as a plain script or import it for its side effect. It has no dependencies. Lengths are in meters and z is up.
// Keep every copy identical. The version below is what a project checks.
(() => {
  const VERSION = "1.5.0";

  // Materials, light, and film. Any WebGL 2 fragment shader can include these.
  const LIGHT = `
float hash(vec3 p) { p = fract(p * .3183099 + .1); p *= 17.; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float noise(vec3 p) { vec3 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f);
  return mix(mix(mix(hash(i), hash(i + vec3(1,0,0)), f.x), mix(hash(i + vec3(0,1,0)), hash(i + vec3(1,1,0)), f.x), f.y), mix(mix(hash(i + vec3(0,0,1)), hash(i + vec3(1,0,1)), f.x), mix(hash(i + vec3(0,1,1)), hash(i + vec3(1,1,1)), f.x), f.y), f.z); }
float fbm(vec3 p) { return noise(p) * .5 + noise(p * 2.03) * .27 + noise(p * 4.1) * .15 + noise(p * 8.3) * .08; }
// A dark studio: one large soft light up left, one tall strip on the right, and a dim floor.
vec3 studio(vec3 r, float rough) { float e = .04 + rough * .9;
  float a = smoothstep(-e, e, .42 - abs(r.x + .45)) * smoothstep(-e, e, .3 - abs(r.z - .62)) * step(-.2, r.y);
  float b = smoothstep(-e, e, .1 - abs(r.x - .72)) * smoothstep(-e, e, .75 - abs(r.z - .1));
  return mix(vec3(.022,.028,.04), vec3(.1,.13,.18), smoothstep(-.4, 1., r.z)) + (a * vec3(2.6,2.4,2.1) + b * vec3(.7,1.,1.7)) / (1. + rough * 3.); }
float D(float h, float a) { float d = h * h * (a * a - 1.) + 1.; return a * a / (3.1416 * d * d); }
// Light from l that leaves toward v: diffuse plus GGX.
vec3 lit(vec3 n, vec3 l, vec3 v, vec3 base, vec3 f0, float rough, float metal) {
  float nl = max(dot(n, l), 0.); vec3 h = normalize(l + v); float a = max(rough * rough, .02), nv = max(dot(n, v), .05), k = a * .5;
  vec3 f = f0 + (1. - f0) * pow(1. - max(dot(h, v), 0.), 5.);
  return nl * (base * (1. - metal) / 3.1416 + f * min(D(max(dot(n, h), 0.), a), 30.) / (4. * (nl * (1. - k) + k) * (nv * (1. - k) + k))); }
// Finishes: 1 planks, 2 tile, 3 fabric, 5 organic, 6 brushed metal, 7 wood, 8 stone, 10 meat, 11 leaf, 12 molded plastic, 13 carbon weave, 14 blasted metal, 15 circuit board, 16 printed layers. 4 is a printed label, which the caller reads.
void finish(int kind, vec3 q, vec2 uv, inout vec3 n, inout vec3 base, inout float rough) {
  if (kind == 1) { float row = floor(q.y / .42), along = q.x + hash(vec3(row, 3., 1.)) * 9., piece = floor(along / 3.1);
    float tone = hash(vec3(row, piece, 7.)), grain = fbm(vec3(along * 1.3, q.y * 17., row + piece));
    base *= .62 + tone * .42 + (grain - .5) * .7; vec2 gap = vec2(fract(q.y / .42) * .42, fract(along / 3.1) * 3.1);
    base *= smoothstep(0., .03, gap.x) * smoothstep(0., .03, gap.y) * .65 + .35; rough = .34 + grain * .28; n = normalize(n + vec3(0., (grain - .5) * .1, 0.)); }
  if (kind == 2) { vec2 g = fract(q.xy / .85), id = floor(q.xy / .85); float edge = min(min(g.x, 1. - g.x), min(g.y, 1. - g.y));
    float line = smoothstep(.012, .03, edge); base = mix(base * .38, base * (.84 + .26 * hash(vec3(id, 2.)) + (fbm(q * 2.6) - .5) * .5), line);
    rough = mix(.9, .2, line); n = normalize(n + vec3(hash(vec3(id, 4.)) - .5, hash(vec3(id, 5.)) - .5, 0.) * .035); }
  if (kind == 3) { float w = sin(q.x * 90.) * sin(q.z * 90. + q.y * 90.); base *= .84 + .1 * w + .3 * (fbm(q * 9.) - .3); rough = .95; n = normalize(n + .16 * vec3(noise(q * 34.) - .5, noise(q * 34. + 9.) - .5, noise(q * 34. + 5.) - .5)); }
  if (kind == 5) { float a = fbm(q * 6.), b = noise(q * 40.); base *= .68 + .62 * a + .12 * (b - .5); n = normalize(n + .42 * vec3(fbm(q * 8.) - .5, fbm(q * 8. + 7.) - .5, fbm(q * 8. + 3.) - .5)); }
  if (kind == 6) { // Ground or brushed: fine streaks along one way on the plane that the surface faces most.
    vec3 k = abs(n); vec2 w = k.z >= k.x && k.z >= k.y ? q.xy : k.x > k.y ? q.yz : q.xz; vec3 V = k.z >= k.x && k.z >= k.y ? vec3(0,1,0) : vec3(0,0,1);
    float s = noise(vec3(w.x * 90., w.y * 9000., 1.)) - .5, t = noise(vec3(w.x * 300., w.y * 21000., 5.)) - .5; n = normalize(n + V * (s * .16 + t * .12)); base *= .97 + .1 * s; }
  if (kind == 7) { float g = fbm(vec3(q.x * 1.6, q.y * 13., q.z * 13.)), pore = noise(vec3(q.x * 60., q.y * 1700., q.z * 1700.)); base *= (.55 + .9 * g) * (1. - .3 * smoothstep(.62, .9, pore)); rough = .42 + .2 * g + .12 * pore; n = normalize(n + vec3(0., pore - .5, 0.) * .07); }
  if (kind == 8) { float g = fbm(q * 1.5) + .5 * fbm(q * 9.); base *= .68 + .42 * g; rough = .45 + .3 * g; }
  if (kind == 10) { float s = sin(q.x * 34. + fbm(q * 5.) * 11.); base = mix(base, vec3(.95,.8,.7), smoothstep(.72, 1., s) * .55) * (.8 + .4 * fbm(q * 8.)); rough = .3; }
  if (kind == 11) { float s = fbm(vec3(q.x * 4., q.y * 4., q.z * 4.)), v = abs(sin(uv.y * 60.)); base *= .6 + .7 * s; base += vec3(.05,.07,.02) * smoothstep(.93, 1., v); n = normalize(n + .5 * vec3(noise(q * 18.) - .5, noise(q * 18. + 3.) - .5, 0.)); }
  if (kind == 12) { vec3 s = q * 5200.; rough += (noise(q * 90.) - .5) * .025; n = normalize(n + .1 * (vec3(noise(s), noise(s + 7.), noise(s + 13.)) - .5)); }
  if (kind == 13 || kind == 15) { // Patterns drawn on the plane that the surface faces most.
    vec3 k = abs(n), U = k.x > k.y && k.x > k.z ? vec3(0,1,0) : vec3(1,0,0), V = k.z >= k.x && k.z >= k.y ? vec3(0,1,0) : vec3(0,0,1); vec2 w = vec2(dot(q, U), dot(q, V));
    if (kind == 13) { w /= .0019; vec2 id = floor(w), e = fract(w) - .5; bool over = mod(id.x + id.y, 4.) < 2.; float s = noise(vec3(w * vec2(over ? 26. : .7, over ? .7 : 26.), 3.)), dip = over ? e.x : e.y;
      base *= (.7 + .6 * s) * (1. - 1.6 * dip * dip); rough = .34; n = normalize(n + (over ? U : V) * (dip * .5 + (s - .5) * .34) + (over ? V : U) * (over ? e.y : e.x) * .1); }
    else { // Copper under a solder mask: runs of fine lines, filled areas, and plated holes.
      w /= .00042; vec2 area = floor(w / 26.); float turn = hash(vec3(area, 2.)), pour = step(.62, hash(vec3(area, 8.))); if (turn > .5) w = w.yx; vec2 id = floor(w), e = abs(fract(w) - .5);
      float run = step(.52, hash(vec3(id.y, floor(w.x / 26.), 5.))) * step(.3, hash(vec3(floor(id.y / 5.), floor(w.x / 13.), 6.))), line = max(run * smoothstep(.27, .2, e.y), pour);
      vec2 hole = fract(w / 6.) - .5; float r = length(hole) * 6., is = step(.86, hash(vec3(floor(w / 6.), 9.))), ring = is * smoothstep(1.05, .95, r); base = mix(base, base * 1.3 + .005, line * (1. - ring)); base = mix(base, vec3(.62,.50,.24), ring * smoothstep(.5, .58, r)); base = mix(base, vec3(.01), is * smoothstep(.55, .48, r));
      rough = .24 + .06 * noise(q * 500.); n = normalize(n + .03 * (vec3(noise(q * 1500.), noise(q * 1500. + 5.), 0.) - .5)); } }
  if (kind == 14) { vec3 s = q * 4200.; rough += (noise(q * 110.) - .5) * .07; n = normalize(n + .13 * (vec3(noise(s), noise(s + 7.), noise(s + 13.)) - .5)); }
  if (kind == 16) { float s = q.z / .0002 * 6.2831853; n = normalize(n + vec3(0., 0., cos(s) * .3 * (1. - abs(n.z)))); base *= .94 + .06 * sin(s); }
}
// From light to screen values.
vec3 film(vec3 c) { c = c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14); c = pow(clamp(c, 0., 1.), vec3(1. / 2.2));
  return clamp(c + (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) / 255., 0., 1.); }
// The photo's film. Bright light rolls off to white and strong colors fade as they do on a sensor. After AgX by Troy Sobotka, fitted by Benjamin Wrensch.
vec3 agx(vec3 c) { c = mat3(.842479062, .042328242, .042375655, .0784336, .878468636, .0784336, .079223745, .079166127, .879142974) * max(c, 0.);
  vec3 x = clamp((log2(max(c, 1e-10)) + 12.47393) / 16.5, 0., 1.), y = x * x, z = y * y; c = 15.5 * z * y - 40.14 * z * x + 31.96 * z - 6.868 * y * x + .4298 * y + .1191 * x - .00232;
  c = pow(max(c, 0.), vec3(1.5)); c = mix(vec3(dot(c, vec3(.2126,.7152,.0722))), c, 1.1);
  c = mat3(1.196879005, -.052896852, -.052971636, -.098020881, 1.151903130, -.098043450, -.099029744, -.098961177, 1.151073673) * c;
  return clamp(c + (fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) - .5) / 255., 0., 1.); }
// The sweep behind the subject: a pool of light that falls off to the corners.
vec3 backdrop(vec2 uv) { return mix(vec3(.36,.362,.367), vec3(.105,.108,.115), smoothstep(.1, 2.3, length(uv * vec2(.85, 1.) - vec2(-.1, .05)))); }
`;

  // Rays against the solids. Each solid is solved exactly in its own space, and a tree of boxes skips the rest.
  const TRACE = `
uniform highp sampler2D solids, tree, planes; uniform int nodes; uniform vec4 clip; // Triangles past the clip plane are cut away.
uint luck; // Set this once for each pixel and pass.
uint white() { luck = luck * 747796405u + 2891336453u; uint w = ((luck >> ((luck >> 28u) + 4u)) ^ luck) * 277803737u; return (w >> 22u) ^ w; }
// The first draws in each pass step evenly through their range from pass to pass, so grain clears sooner than with plain chance.
const uint STRIDE[16] = uint[16](1779033703u,3144134277u,1013904242u,2773480762u,1359893119u,2600822924u,528734635u,1541459225u,3418070365u,1654270251u,2438529370u,355462361u,1731405415u,2394180231u,3675008525u,1203062813u); uint turnNow; int draw;
float rnd() { uint w = white(); if (draw < 16) w += STRIDE[draw] * turnNow; draw++; if (draw == 16) luck ^= turnNow * 2654435769u; return float(w >> 8u) * 5.9604645e-8; }
void seed(ivec2 at, int pass) { luck = uint(at.x) * 1973u + uint(at.y) * 9277u; white(); luck ^= uint(at.y) * 7919u; white(); draw = 0; turnNow = uint(pass); }
struct Hit { float t; vec3 n; int id; vec3 g; vec2 at; bool back; }; // g is the true surface direction, n the shading one.
struct Skin { vec3 base; float alpha, rough, metal, glow; int kind; };
vec4 cell(highp sampler2D from, int i) { return texelFetch(from, ivec2(i & 1023, i >> 10), 0); }
Skin skin(int id) { vec4 a = cell(solids, id * 6 + 4), b = cell(solids, id * 6 + 5); int kind = int(b.z + .5); return Skin(a.rgb, a.a, b.x, b.y, b.w, kind & 31); }
vec3 split24(float v) { return vec3(floor(v / 65536.), floor(mod(v, 65536.) / 256.), mod(v, 256.)) / 255.; }
vec3 unfold(float v) { vec2 e = vec2(floor(v / 4096.), mod(v, 4096.)) / 2047.5 - 1.; vec3 n = vec3(e, 1. - abs(e.x) - abs(e.y)); if (n.z < 0.) n.xy = (1. - abs(n.yx)) * vec2(n.x < 0. ? -1. : 1., n.y < 0. ? -1. : 1.); return normalize(n); }
// The skin where a ray landed. Triangles blend the colors of their corners.
Skin skin(Hit hit) { Skin s = skin(hit.id); if (int(cell(solids, hit.id * 6 + 5).z + .5) >> 5 != 4) return s;
  vec3 c = split24(cell(solids, hit.id * 6).w) * (1. - hit.at.x - hit.at.y) + split24(cell(solids, hit.id * 6 + 1).w) * hit.at.x + split24(cell(solids, hit.id * 6 + 2).w) * hit.at.y; s.base = c * c; return s; }
void side(vec3 o, vec3 d, vec3 h, float s, inout float a, inout float b, inout vec3 na, inout vec3 nb) {
  vec3 at = 1. / d, t = -o * at, k = abs(at) * h, p = t - k, q = t + k;
  for (int i = 0; i < 3; i++) {
    vec3 e = vec3(0.); e[i] = 1.; if (s != 0.) e[(i + 1) % 3] = s;
    if (p[i] > a) { a = p[i]; na = -sign(d[i]) * e; }
    if (q[i] < b) { b = q[i]; nb = sign(d[i]) * e; }
  } }
vec3 safe(vec3 d) { return mix(d, vec3(1e-7), lessThan(abs(d), vec3(1e-7))); }
// The nearest hit past "least" with one solid, or NONE. The direction n points out of the material.
const float NONE = -1e30;
float meet(int shape, vec4 a, vec3 o, vec3 d, float least, out vec3 n) {
  float near = -1e9, far = 1e9; vec3 nn = vec3(0.), nf = vec3(0.); n = vec3(0.);
  if (shape == 0) { // A box with its edges cut.
    side(o, safe(d), a.xyz, 0., near, far, nn, nf); if (near > far || far < least) return NONE;
    if (a.w > 0.) { vec3 h = a.xyz + a.yzx - a.w; side(o + o.yzx, safe(d + d.yzx), h, 1., near, far, nn, nf); side(o - o.yzx, safe(d - d.yzx), h, -1., near, far, nn, nf); }
  } else if (shape == 1) { // A tube or cone from z 0 to 1. The third value: 1 and 2 close the ends, 4 leaves out the wall, 8 is the wall of a hole. The fourth is a hole in the ends.
    float slope = a.y - a.x, r = a.x + slope * o.z, A = dot(d.xy, d.xy) - slope * slope * d.z * d.z, B = dot(o.xy, d.xy) - r * slope * d.z, C = dot(o.xy, o.xy) - r * r, best = 1e9;
    float root = B * B - A * C; int ends = int(a.z);
    if ((ends & 4) == 0 && root >= 0. && abs(A) > 1e-12) { root = sqrt(root); for (int i = 0; i < 2; i++) { float t = (-B + (i == 0 ? -root : root)) / A, z = o.z + t * d.z; if (t > least && t < best && z >= 0. && z <= 1.) { best = t; n = vec3(o.xy + t * d.xy, -slope * (a.x + slope * z)) * ((ends & 8) == 0 ? 1. : -1.); } } }
    if (abs(d.z) > 1e-9) for (int i = 0; i < 2; i++) { if ((ends & (i + 1)) == 0) continue; float t = (float(i) - o.z) / d.z; vec2 q = o.xy + t * d.xy; float e = i == 0 ? a.x : a.y; if (t > least && t < best && dot(q, q) <= e * e && dot(q, q) >= a.w * a.w) { best = t; n = vec3(0., 0., i == 0 ? -1. : 1.); } }
    return best < 1e8 ? best : NONE;
  } else if (shape == 2) { // A ball of radius one.
    float A = dot(d, d), B = dot(o, d), root = B * B - A * (dot(o, o) - 1.); if (root < 0.) return NONE; root = sqrt(root);
    near = (-B - root) / A; far = (-B + root) / A; nn = o + near * d; nf = o + far * d;
  } else { // The space behind a set of planes.
    int first = int(a.x), last = first + int(a.y);
    for (int i = first; i < last; i++) { vec4 p = cell(planes, i); float e = dot(p.xyz, d), g = p.w - dot(p.xyz, o);
      if (abs(e) < 1e-9) { if (g < 0.) return NONE; continue; } float t = g / e;
      if (e < 0.) { if (t > near) { near = t; nn = p.xyz; } } else if (t < far) { far = t; nf = p.xyz; }
      if (near > far) return NONE; }
  }
  if (near > far) return NONE;
  if (near > least) { n = nn; return near; } if (far > least) { n = nf; return far; } return NONE; }
// With "any", stops at the first solid that blocks light. Clear and glowing solids let light by.
bool trace(vec3 o, vec3 d, float least, float most, bool any, out Hit hit) {
  hit = Hit(most, vec3(0.), -1, vec3(0.), vec2(0.), false); vec3 at = 1. / safe(d); int i = 0; float down = dot(clip.xyz, d), room = clip.w - dot(clip.xyz, o);
  if (down < 0.) least = max(least, room / down); else if (down > 0.) hit.t = min(most, room / down); else if (room < 0.) return false; if (hit.t <= least) return false;
  for (int guard = 0; guard < 32768 && i < nodes; guard++) {
    vec4 a = cell(tree, i * 2), b = cell(tree, i * 2 + 1); vec3 p = (a.xyz - o) * at, q = (b.xyz - o) * at, lo = min(p, q), hi = max(p, q);
    if (max(max(lo.x, lo.y), max(lo.z, least)) > min(min(hi.x, hi.y), min(hi.z, hit.t))) { i = int(a.w); continue; }
    if (b.w >= 0.) { int list = int(b.w), first = list >> 2, last = first + (list & 3);
      for (int k = first; k < last; k++) {
        vec4 c = cell(solids, k * 6 + 5); if (any && (c.w > 0. || cell(solids, k * 6 + 4).a < 1.)) continue;
        if (int(c.z + .5) >> 5 == 4) { // A triangle.
          vec3 e = cell(solids, k * 6 + 1).xyz, f = cell(solids, k * 6 + 2).xyz, s = o - cell(solids, k * 6).xyz, h = cross(d, f); float w = dot(e, h); if (w == 0.) continue;
          float u = dot(s, h) / w; if (u < 0. || u > 1.) continue; vec3 q = cross(s, e); float v = dot(d, q) / w; if (v < 0. || u + v > 1.) continue;
          float t = dot(f, q) / w; if (t <= least || t >= hit.t) continue;
          hit.t = t; hit.id = k; hit.at = vec2(u, v); hit.g = cross(e, f); if (any) return true; continue;
        }
        vec4 x = cell(solids, k * 6), y = cell(solids, k * 6 + 1), z = cell(solids, k * 6 + 2), h = cell(solids, k * 6 + 3); vec3 n;
        vec3 oo = vec3(dot(x, vec4(o, 1.)), dot(y, vec4(o, 1.)), dot(z, vec4(o, 1.))), dd = vec3(dot(x.xyz, d), dot(y.xyz, d), dot(z.xyz, d));
        float close = -dot(oo, dd) / dot(dd, dd), t = meet(int(c.z + .5) >> 5, h, oo + dd * close, dd, least - close, n); if (t == NONE) continue; t += close; // Solved from the nearest point, where small numbers stay exact.
        if (t > least && t < hit.t) { hit.t = t; hit.n = n; hit.id = k; hit.g = vec3(0.); if (any) return true; }
      } }
    i++;
  }
  if (hit.id < 0) return false;
  if (hit.g != vec3(0.)) { vec3 e = cell(solids, hit.id * 6 + 3).xyz; hit.g = normalize(hit.g); hit.n = normalize(unfold(e.x) * (1. - hit.at.x - hit.at.y) + unfold(e.y) * hit.at.x + unfold(e.z) * hit.at.y);
    if (dot(hit.g, hit.n) < 0.) hit.g = -hit.g; hit.back = dot(hit.g, d) > 0.; if (hit.back) { hit.g = -hit.g; hit.n = -hit.n; }
    float lean = dot(hit.n, d); if (lean > -.02) hit.n = normalize(hit.n - d * (lean + .02)); return true; }
  vec3 n = hit.n; hit.n = normalize(cell(solids, hit.id * 6).xyz * n.x + cell(solids, hit.id * 6 + 1).xyz * n.y + cell(solids, hit.id * 6 + 2).xyz * n.z);
  hit.back = dot(hit.n, d) > 0.; if (hit.back) hit.n = -hit.n; hit.g = hit.n; return true; }
bool blocked(vec3 o, vec3 d, float least, float most) { Hit hit; return trace(o, d, least, most, true, hit); }
mat3 frame(vec3 n) { vec3 a = normalize(abs(n.z) < .9 ? cross(n, vec3(0,0,1)) : cross(n, vec3(1,0,0))); return mat3(a, cross(n, a), n); }
vec3 around(vec3 n) { float r = rnd(), t = 6.2831853 * rnd(), s = sqrt(r); return frame(n) * vec3(cos(t) * s, sin(t) * s, sqrt(1. - r)); }
// A small facet for a rough mirror.
vec3 facet(vec3 n, float rough) { float a = max(rough * rough, .002), r = rnd(), t = 6.2831853 * rnd(), c = sqrt((1. - r) / (1. + (a * a - 1.) * r)), s = sqrt(max(0., 1. - c * c)); return frame(n) * vec3(cos(t) * s, sin(t) * s, c); }
`;

  // Solids. `move` takes a solid's own space to the scene, as three rows of four.
  const sub = (a, b) => a.map((value, i) => value - b[i]), dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const unit = (a) => { const size = Math.hypot(...a) || 1; return a.map((value) => value / size); };
  const STILL = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0];
  const join = (a, b) => [0, 1, 2].flatMap((r) => [0, 1, 2, 3].map((k) => a[r * 4] * b[k] + a[r * 4 + 1] * b[4 + k] + a[r * 4 + 2] * b[8 + k] + (k === 3 ? a[r * 4 + 3] : 0)));
  const place = ([x, y, z], turn = 0, tip = 0, size = 1) => { const [c, s, d, e] = [Math.cos(turn), Math.sin(turn), Math.cos(tip), Math.sin(tip)]; return [c * d * size, -s * size, c * e * size, x, s * d * size, c * size, s * e * size, y, -e * size, 0, d * size, z]; };
  const stretch = ([x, y, z], [a, b, c]) => [a, 0, 0, x, 0, b, 0, y, 0, 0, c, z];
  function solid(shape, move, form, mat, low, high, planes) {
    const a = [1e9, 1e9, 1e9], b = [-1e9, -1e9, -1e9];
    for (let r = 0; r < 3; r++) {
      const m = move.slice(r * 4, r * 4 + 4), middle = m[0] * (low[0] + high[0]) / 2 + m[1] * (low[1] + high[1]) / 2 + m[2] * (low[2] + high[2]) / 2 + m[3];
      const half = shape === 2 ? Math.hypot(m[0], m[1], m[2]) : [0, 1, 2].reduce((sum, k) => sum + Math.abs(m[k]) * (high[k] - low[k]) / 2, 0);
      a[r] = middle - half; b[r] = middle + half;
    }
    return { shape, move, form, mat, low: a, high: b, planes, own: [low, high] };
  }
  const moved = (item, by) => (by ? solid(item.shape, join(by, item.move), item.form, item.mat, ...item.own, item.planes) : item);
  const solids = {
    box(move, low, high, mat, cut = 0) { const h = sub(high, low).map((value) => value / 2); return [solid(0, join(move, stretch(low.map((value, i) => value + h[i]), [1, 1, 1])), [...h, Math.min(cut, ...h)], mat, h.map((v) => -v), h)]; },
    // Rings stacked up z: [z, half width, half depth, squareness, x, y].
    loft(move, rings, mat, caps = true) {
      const out = [];
      for (let i = 0; i < rings.length - 1; i++) {
        const [z, rx, ry = rx, , x = 0, y = 0] = rings[i], [Z, RX, RY = RX] = rings[i + 1];
        const wide = Math.max(rx, RX), deep = Math.max(ry, RY); if (wide < 1e-6 || deep < 1e-6) continue;
        const ends = (caps && i === 0 ? 1 : 0) + (caps && i === rings.length - 2 ? 2 : 0);
        const least = Math.max(wide, deep) * 1e-3, tall = Math.abs(Z - z) < least ? least : Z - z, form = [rx / wide, RX / wide, ends, 0];
        out.push(solid(1, join(move, stretch([x, y, z], [wide, deep, tall])), form, mat, [-1, -1, 0], [1, 1, 1]));
      }
      return out;
    },
    ball: (move, at, size, mat) => [solid(2, join(move, stretch(at, size)), [0, 0, 0, 0], mat, [-1, -1, -1], [1, 1, 1])],
    // Matching convex outlines stacked up z: [z, [[x, y], ...]].
    hull(move, rings, mat) {
      const planes = [], all = rings.flatMap(([z, ring]) => ring.map(([x, y]) => [x, y, z])), middle = [0, 1, 2].map((i) => all.reduce((sum, p) => sum + p[i], 0) / all.length);
      const add = (a, b, c) => { let n = cross(sub(b, a), sub(c, a)); if (Math.hypot(...n) < 1e-14) return; n = unit(n); let w = dot(n, a); if (dot(n, middle) > w) { n = n.map((v) => -v); w = -w; } if (!planes.some((p) => dot(p, n) > .99999 && Math.abs(p[3] - w) < 1e-7)) planes.push([...n, w]); };
      hullFaces(rings).forEach(([a, b, c, d]) => { add(a, b, c); if (Math.hypot(...sub(a, b)) < 1e-9) add(b, c, d); });
      const pick = (f) => [0, 1, 2].map((i) => f(...all.map((p) => p[i])));
      return [solid(3, move, [0, planes.length, 0, 0], mat, pick(Math.min), pick(Math.max), planes)];
    },
  };
  function hullFaces(rings) {
    const faces = [], at = ([z, ring], i) => [...ring[i % ring.length], z];
    for (let j = 0; j < rings.length - 1; j++) for (let i = 0; i < rings[j][1].length; i++) faces.push([at(rings[j], i), at(rings[j], i + 1), at(rings[j + 1], i + 1), at(rings[j + 1], i)]);
    faces.push(rings[0][1].map(([x, y]) => [x, y, rings[0][0]]).reverse(), rings.at(-1)[1].map(([x, y]) => [x, y, rings.at(-1)[0]]));
    return faces;
  }

  // Triangles. A mesh is { pos, nrm, col, color, alpha, rough, metal, kind, glow, mr, skins }. `mr` holds metal, rough and, with `skins`, the finish at each corner. `pos` has nine numbers a triangle, and colors from 0 to 1 as a screen shows them.
  // Without `nrm`, corners that meet at a gentle angle are smoothed and sharp edges stay sharp.
  function soften(pos, crease = 38) {
    const count = pos.length / 9, faces = new Float32Array(count * 3), areas = new Float32Array(count * 3), out = new Float32Array(pos.length), limit = Math.cos(crease * Math.PI / 180);
    let size = 0; for (let i = 0; i < pos.length; i++) size = Math.max(size, Math.abs(pos[i]));
    const grid = 2e5 / (size || 1), heads = new Map(), next = new Int32Array(count * 3).fill(-1), spot = new Array(count * 3);
    for (let i = 0; i < count; i++) {
      const p = i * 9, a = pos[p + 3] - pos[p], b = pos[p + 4] - pos[p + 1], c = pos[p + 5] - pos[p + 2], d = pos[p + 6] - pos[p], e = pos[p + 7] - pos[p + 1], f = pos[p + 8] - pos[p + 2];
      const n = [b * f - c * e, c * d - a * f, a * e - b * d], long = Math.hypot(...n) || 1;
      for (let k = 0; k < 3; k++) { areas[i * 3 + k] = n[k]; faces[i * 3 + k] = n[k] / long; const q = p + k * 3, id = `${Math.round(pos[q] * grid)},${Math.round(pos[q + 1] * grid)},${Math.round(pos[q + 2] * grid)}`; spot[i * 3 + k] = id; next[i * 3 + k] = heads.get(id) ?? -1; heads.set(id, i * 3 + k); }
    }
    for (let i = 0; i < count * 3; i++) {
      const own = Math.floor(i / 3) * 3; let x = 0, y = 0, z = 0;
      for (let j = heads.get(spot[i]), guard = 0; j >= 0 && guard < 64; j = next[j], guard++) { const f = Math.floor(j / 3) * 3; if (faces[own] * faces[f] + faces[own + 1] * faces[f + 1] + faces[own + 2] * faces[f + 2] >= limit) { x += areas[f]; y += areas[f + 1]; z += areas[f + 2]; } }
      const long = Math.hypot(x, y, z); out.set(long ? [x / long, y / long, z / long] : faces.subarray(own, own + 3), i * 3);
    }
    return out;
  }
  // A direction as one whole number below 2^24.
  function fold(x, y, z) { const s = Math.abs(x) + Math.abs(y) + Math.abs(z) || 1; let a = x / s, b = y / s; if (z < 0) [a, b] = [(1 - Math.abs(b)) * (a < 0 ? -1 : 1), (1 - Math.abs(a)) * (b < 0 ? -1 : 1)]; return Math.round((a + 1) * 2047.5) * 4096 + Math.round((b + 1) * 2047.5); }

  // Puts solids and triangles in one tree and lays both out as numbers for the graphics chip.
  function pack(list, meshes = []) {
    const count = list.length + meshes.reduce((sum, mesh) => sum + Math.floor(mesh.pos.length / 9), 0), box = new Float32Array(count * 6), order = new Uint32Array(count), planes = [], tree = new Float32Array(Math.max(1, count * 2) * 8); let used = 0, at = 0;
    const slack = (value, way) => value + way * (Math.abs(value) * 2e-7 + 1e-9);
    list.forEach((item) => { for (let a = 0; a < 3; a++) { box[at * 6 + a] = slack(item.low[a], -1); box[at * 6 + 3 + a] = slack(item.high[a], 1); } at++; });
    for (const { pos } of meshes) for (let p = 0; p + 8 < pos.length; p += 9, at++) for (let a = 0; a < 3; a++) { const x = pos[p + a], y = pos[p + 3 + a], z = pos[p + 6 + a]; box[at * 6 + a] = slack(Math.min(x, y, z), -1); box[at * 6 + 3 + a] = slack(Math.max(x, y, z), 1); }
    for (let i = 0; i < count; i++) order[i] = i;
    const BINS = 12, bins = new Float64Array(BINS * 7), right = new Float64Array(BINS), middle = (i, a) => box[i * 6 + a] + box[i * 6 + 3 + a];
    const half = (b, o) => { const x = b[o + 3] - b[o], y = b[o + 4] - b[o + 1], z = b[o + 5] - b[o + 2]; return x * y + y * z + z * x; };
    const grow = (b, o, c, p) => { for (let a = 0; a < 3; a++) { if (c[p + a] < b[o + a]) b[o + a] = c[p + a]; if (c[p + 3 + a] > b[o + 3 + a]) b[o + 3 + a] = c[p + 3 + a]; } };
    const EMPTY = [1e30, 1e30, 1e30, -1e30, -1e30, -1e30], swap = (i, j) => { const k = order[i]; order[i] = order[j]; order[j] = k; };
    (function split(from, to) {
      const node = used++, own = [...EMPTY], mid = [1e30, 1e30, 1e30, -1e30, -1e30, -1e30]; let leaf = -1;
      for (let i = from; i < to; i++) { grow(own, 0, box, order[i] * 6); for (let a = 0; a < 3; a++) { const m = middle(order[i], a); if (m < mid[a]) mid[a] = m; if (m > mid[a + 3]) mid[a + 3] = m; } }
      if (to - from <= 2) leaf = from * 4 + to - from;
      else {
        let best = 1e60, axis = -1, cut = 0;
        for (let a = 0; a < 3; a++) {
          const wide = mid[a + 3] - mid[a]; if (!(wide > 0)) continue; const k = BINS * .999999 / wide;
          for (let b = 0; b < BINS; b++) { for (let e = 0; e < 6; e++) bins[b * 7 + e] = EMPTY[e]; bins[b * 7 + 6] = 0; }
          for (let i = from; i < to; i++) { const b = Math.floor((middle(order[i], a) - mid[a]) * k); grow(bins, b * 7, box, order[i] * 6); bins[b * 7 + 6]++; }
          let run = [...EMPTY], number = 0; for (let b = BINS - 1; b > 0; b--) { grow(run, 0, bins, b * 7); number += bins[b * 7 + 6]; right[b] = number ? half(run, 0) * number : 1e50; }
          run = [...EMPTY]; number = 0; for (let b = 0; b < BINS - 1; b++) { grow(run, 0, bins, b * 7); number += bins[b * 7 + 6]; if (!number) continue; const cost = half(run, 0) * number + right[b + 1]; if (cost < best) { best = cost; axis = a; cut = mid[a] + (b + 1) / k; } }
        }
        let part = from; if (axis >= 0) for (let i = from; i < to; i++) if (middle(order[i], axis) < cut) swap(i, part++);
        if (part === from || part === to) part = (from + to) >> 1;
        split(from, part); split(part, to);
      }
      tree.set(own.slice(0, 3), node * 8); tree[node * 8 + 3] = used; tree.set(own.slice(3), node * 8 + 4); tree[node * 8 + 7] = leaf;
    })(0, count);
    const numbers = new Float32Array(count * 24), starts = []; at = list.length; for (const mesh of meshes) { starts.push(at); at += Math.floor(mesh.pos.length / 9); }
    const slot = new Uint32Array(count); order.forEach((i, k) => { slot[i] = k; });
    list.forEach((item, i) => {
      const { shape, move: m, form, mat, planes: own } = item, a = [m[0], m[4], m[8]], b = [m[1], m[5], m[9]], c = [m[2], m[6], m[10]], size = dot(a, cross(b, c)) || 1e-12;
      const rows = [cross(b, c), cross(c, a), cross(a, b)].map((row) => { const r = row.map((value) => value / size); return [...r, -dot(r, [m[3], m[7], m[11]])]; });
      const values = own ? [planes.length, own.length, 0, 0] : form; if (own) planes.push(...own);
      numbers.set([...rows.flat(), ...values, ...mat.c, mat.alpha ?? 1, mat.rough, mat.metal || 0, (mat.kind || 0) + 32 * shape, mat.glow || 0], slot[i] * 24);
    });
    meshes.forEach((mesh, which) => {
      const { pos, col, color = [.6, .6, .62] } = mesh, nrm = mesh.nrm || soften(pos, mesh.crease), byte = (v) => Math.round(Math.sqrt(linear(Math.min(1, Math.max(0, v)))) * 255);
      for (let t = 0; t < Math.floor(pos.length / 9); t++) {
        const o = slot[starts[which] + t] * 24, p = t * 9; let red = 0, green = 0, blue = 0;
        for (let k = 0; k < 3; k++) {
          const q = p + k * 3, r = byte(col ? col[q] : color[0]), g = byte(col ? col[q + 1] : color[1]), b = byte(col ? col[q + 2] : color[2]); red += r * r; green += g * g; blue += b * b;
          for (let a = 0; a < 3; a++) numbers[o + k * 4 + a] = pos[q + a] - (k ? pos[p + a] : 0);
          numbers[o + k * 4 + 3] = r * 65536 + g * 256 + b; numbers[o + 12 + k] = fold(nrm[q], nrm[q + 1], nrm[q + 2]);
        }
        const mr = mesh.mr; numbers.set([red / 195075, green / 195075, blue / 195075, mesh.alpha ?? 1, mr ? Math.max(.12, mr[p + 1]) : mesh.rough ?? .42, mr ? mr[p] : mesh.metal ?? 0, (mr && mesh.skins ? mr[p + 2] : mesh.kind ?? 0) + 128, mesh.glow ?? 0], o + 16);
      }
    });
    return { solids: numbers, tree: count ? tree.subarray(0, used * 8) : [], planes: planes.flat(), nodes: count ? used : 0, count };
  }
  // The packed solids as textures. `bind` gives them to a program that includes TRACE.
  function load(gl, packed) {
    const made = ["solids", "tree", "planes"].map((name) => {
      const values = packed[name], rows = Math.max(1, Math.ceil(values.length / 4096)), data = new Float32Array(rows * 4096); data.set(values);
      const texture = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, 1024, rows, 0, gl.RGBA, gl.FLOAT, data);
      for (const key of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, key, gl.NEAREST);
      return [name, texture];
    });
    return {
      bind(place, unit) { made.forEach(([name, texture], i) => { gl.activeTexture(gl.TEXTURE0 + unit + i); gl.bindTexture(gl.TEXTURE_2D, texture); gl.uniform1i(place(name), unit + i); }); gl.uniform1i(place("nodes"), packed.nodes); },
      free() { made.forEach(([, texture]) => gl.deleteTexture(texture)); },
    };
  }

  // Objects. An object is plain data: { name, size, materials, parts }. A part is one of
  //   { box: [low, high], cut }, { loft: [[z, radius, radius], ...], caps }, { ball: [center, sizes] },
  //   { prism: outline, z: [low, high], cut, taper }, { wall: outline, z, thick, cut, taper, skip }, { rod: points, r },
  // with a material name in `mat`, and optional `at`, `turn` (about z), `tip` (about y), `cover` (hidden in a cutaway), and `ring: [count, radius]`.
  const linear = (value) => (value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4);
  const stuff = ({ color, ...more }) => ({ c: [1, 3, 5].map((i) => linear(parseInt(color.slice(i, i + 2), 16) / 255)), rough: .5, metal: 0, kind: 0, glow: 0, alpha: 1, ...more });
  // Moves each side of a convex outline, given counterclockwise, inward.
  function inset(ring, by) {
    const sides = ring.map(([x, y], i) => { const [X, Y] = ring[(i + 1) % ring.length], long = Math.hypot(X - x, Y - y), n = [-(Y - y) / long, (X - x) / long]; return [...n, n[0] * x + n[1] * y + by]; });
    return ring.map((_, i) => { const [a, b, c] = sides[(i + ring.length - 1) % ring.length], [d, e, f] = sides[i], g = a * e - b * d; return [(c * e - b * f) / g, (a * f - c * d) / g]; });
  }
  function basics(object, { cutaway = false } = {}) {
    const out = [], materials = Object.fromEntries(Object.entries(object.materials).map(([name, value]) => [name, stuff(value)]));
    for (const part of object.parts) {
      if (cutaway && part.cover) continue;
      const mat = materials[part.mat], move = place(part.at || [0, 0, 0], part.turn, part.tip), add = (kind, values, inner = STILL, more = {}) => {
        const count = part.ring?.[0] || 1;
        for (let i = 0; i < count; i++) out.push({ kind, values, mat, move: join(move, part.ring ? join(place([0, 0, 0], (i / count) * Math.PI * 2), join(place([part.ring[1], 0, 0]), inner)) : inner), ...more });
      };
      if (part.box) add("box", [...part.box, part.cut || 0]);
      if (part.loft) add("loft", part.loft, STILL, { caps: part.caps !== false });
      if (part.ball) add("ball", part.ball);
      if (part.prism) { const [low, high] = part.z, cut = part.cut || 0, taper = part.taper || 0; add("hull", cut ? [[low, inset(part.prism, cut)], [low + cut, part.prism], [high - cut, inset(part.prism, taper)], [high, inset(part.prism, taper + cut)]] : [[low, part.prism], [high, inset(part.prism, taper)]]); }
      if (part.wall) {
        const [low, high] = part.z, thick = part.thick, taper = part.taper || 0, rings = [part.wall, inset(part.wall, taper), inset(part.wall, taper + thick), inset(part.wall, thick)];
        part.wall.forEach((_, i) => { if (part.skip?.includes(i)) return; const j = (i + 1) % part.wall.length; add("hull", [[low, [rings[0][i], rings[0][j], rings[3][j], rings[3][i]]], [high, [rings[1][i], rings[1][j], rings[2][j], rings[2][i]]]]); });
      }
      if (part.rod) part.rod.forEach((p, i) => {
        if (i) add("ball", [p, [part.r, part.r, part.r]]);
        const q = part.rod[i + 1]; if (!q) return; const way = sub(q, p), long = Math.hypot(...way);
        add("loft", [[0, part.r], [long, part.r]], place(p, Math.atan2(way[1], way[0]), Math.acos(way[2] / long)), { caps: true });
      });
    }
    return out;
  }
  const build = (object, options, base = STILL) => basics(object, options).flatMap(({ kind, values, mat, move, caps }) => {
    const at = join(base, move);
    return kind === "box" ? solids.box(at, values[0], values[1], mat, values[2]) : kind === "loft" ? solids.loft(at, values, mat, caps) : kind === "ball" ? solids.ball(at, values[0], values[1], mat) : solids.hull(at, values, mat);
  });
  const objects = {};

  function program(gl, vertex, fragment) {
    const made = gl.createProgram(), parts = [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]].map(([type, text]) => { const shader = gl.createShader(type); gl.shaderSource(shader, text); gl.compileShader(shader); gl.attachShader(made, shader); return shader; });
    gl.linkProgram(made);
    if (!gl.getProgramParameter(made, gl.LINK_STATUS) && !gl.isContextLost()) throw new Error(parts.map((shader) => gl.getShaderInfoLog(shader)).join("\n") || gl.getProgramInfoLog(made));
    const places = {};
    return { made, use: () => gl.useProgram(made), at: (name) => (places[name] ??= gl.getUniformLocation(made, name)) };
  }
  const SCREEN = "#version 300 es\nout vec2 T; void main() { T = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.; gl_Position = vec4(T * 2. - 1., 0., 1.); }";
  // A path tracer for one object on a studio floor. `volume` colors the air: rgb and how thick it is there.
  // The lights stand still relative to the camera, as if the subject turned on a table.
  const STUDIO = (volume, uniforms, free = false) => `#version 300 es
precision highp float; precision highp int; in vec2 T; out vec4 result;
uniform vec2 size; uniform vec3 eye, aim, low, high; uniform float reach, fog, floorZ, scale, lens, focus; uniform int pass, noFloor; ${free ? "uniform mat4 back;" : ""} ${uniforms}
${LIGHT}${TRACE}
vec4 volume(vec3 p) { ${volume || "return vec4(0.);"} }
// Seen from the camera: x right, y away, z up. A big softbox overhead, a tall strip behind on the right, and a long one low on the left.
const vec3 KEY = vec3(-.42,.16,.88), RIM = vec3(.86,.42,.34), SIDE = vec3(-.95,-.12,.26);
const vec2 KEYS = vec2(.62,.44), RIMS = vec2(.13,.62), SIDES = vec2(.16,.42);
const vec3 WARM = vec3(9.4,9.15,8.8), COOL = vec3(7.2,7.7,8.4), SOFT = vec3(2.3,2.28,2.25);
const float ODDS = .6, ODDR = .24, ODDL = .16;
float card(vec3 d, vec3 way, vec2 half2, float soft) { vec3 q = d * frame(normalize(way)); if (q.z < .001) return 0.; vec2 e = smoothstep(half2 + soft, half2 - soft, abs(q.xy / q.z)); return e.x * e.y; }
// A softbox is brighter in the middle and ends in a thin dark hem.
float cloth(vec2 e) { vec2 hem = smoothstep(1., .93, abs(e)); return (1.22 - .34 * dot(e, e)) * hem.x * hem.y; }
// The light of one lamp along d, and how likely a draw aimed at the lamps is to pick that way.
vec4 lamp(vec3 d, vec3 way, vec2 half2, vec3 tint, float odds) { vec3 q = d * frame(normalize(way)); if (q.z < .001) return vec4(0.); vec2 e = q.xy / (q.z * half2); if (max(abs(e.x), abs(e.y)) >= 1.) return vec4(0.); return vec4(tint * cloth(e), odds / (4. * half2.x * half2.y * q.z * q.z * q.z)); }
vec4 lamps(vec3 d) { return lamp(d, KEY, KEYS, WARM, ODDS) + lamp(d, RIM, RIMS, COOL, ODDR) + lamp(d, SIDE, SIDES, SOFT, ODDL); }
// The rest of the room: the lit sweep behind, a white card at the left, a dim ceiling, and black flags that give metal its edges.
vec3 room(vec3 d) { vec3 c = mix(vec3(.075,.075,.077), vec3(.18,.182,.187), smoothstep(-.3, .9, d.z));
  c += vec3(.40,.403,.41) * smoothstep(-.15, .95, d.y) * smoothstep(.95, .1, d.z); c += vec3(.26,.257,.253) * card(d, vec3(-1.,.25,.12), vec2(.5,.75), .22); c += vec3(.2,.204,.212) * card(d, vec3(.55,-.8,.35), vec2(.28,.6), .16);
  return c * (1. - .85 * card(d, vec3(1.,-.05,.2), vec2(.24,1.4), .1)) * (1. - .7 * card(d, vec3(-.55,.9,.25), vec2(.09,1.6), .06)); }
float GGX(float h, float a) { float d = h * h * (a * a - 1.) + 1.; return a * a / (3.1415927 * d * d); }
float hide(float c, float a) { return 2. * c / (c + sqrt(a * a + (1. - a * a) * c * c)); }
// A facet that the viewer can see. After Heitz 2018.
vec3 facing(vec3 n, vec3 v, float a) { mat3 f = frame(n); vec3 e = v * f, h = normalize(vec3(a * e.xy, max(e.z, 1e-4))); float len = dot(h.xy, h.xy); vec3 x = len > 1e-9 ? vec3(-h.y, h.x, 0.) / sqrt(len) : vec3(1,0,0), y = cross(h, x);
  float r = sqrt(rnd()), t = 6.2831853 * rnd(), p = r * cos(t), q = r * sin(t), s = .5 * (1. + h.z); q = (1. - s) * sqrt(max(0., 1. - p * p)) + s * q; vec3 m = p * x + q * y + sqrt(max(0., 1. - p * p - q * q)) * h; return f * normalize(vec3(a * m.xy, max(m.z, 1e-5))); }
// What a surface sends from l to v, with the slant of l in it. The last value is how likely a draw from the surface is to pick l.
vec4 answer(vec3 n, vec3 v, vec3 l, vec3 base, vec3 f0, float a, float metal, float shine) {
  float nl = dot(n, l), nv = max(dot(n, v), .02); if (nl <= 0.) return vec4(0.); vec3 h = normalize(l + v); float vh = max(dot(v, h), 0.), d = GGX(max(dot(n, h), 0.), a), g = hide(nv, a), spread = d * g / (4. * nv);
  vec3 fr = f0 + (1. - f0) * pow(1. - vh, 5.); return vec4(fr * spread * hide(nl, a) * (1. + f0 * a * .45) + base * (1. - metal) * (1. - fr) * nl / 3.1415927, mix(nl / 3.1415927, spread, shine)); }
void main() {
  seed(ivec2(gl_FragCoord.xy), pass); bool probe = pass < 0;
  vec2 spot = vec2(rnd(), rnd()); spot = mix(sqrt(2. * spot) - 1., 1. - sqrt(max(2. - 2. * spot, 0.)), step(.5, spot)) * .85; // Pixels overlap a little, as they do behind a lens.
  vec2 uv = (2. * (gl_FragCoord.xy + (probe ? vec2(0.) : spot)) - size) / size.y; if (probe) uv *= .45;
  ${free ? `vec2 at2 = uv * vec2(size.y / size.x, 1.); vec4 a4 = back * vec4(at2, -1., 1.), b4 = back * vec4(at2, 1., 1.), l4 = back * vec4(-1., 0., -1., 1.), r4 = back * vec4(1., 0., -1., 1.), d4 = back * vec4(0., -1., -1., 1.), u4 = back * vec4(0., 1., -1., 1.);
  vec3 o = a4.xyz / a4.w, d = normalize(b4.xyz / b4.w - o), r = normalize(r4.xyz / r4.w - l4.xyz / l4.w), u = normalize(u4.xyz / u4.w - d4.xyz / d4.w), f = cross(u, r);`
    : `vec3 f = normalize(aim - eye), r = normalize(cross(f, vec3(0,0,1))), u = cross(r, f), o = eye, d = normalize(f + .30 * (uv.x * r + uv.y * u));`}
  if (lens > 0. && !probe) { float near = length(o - eye), t = 6.2831853 * rnd(), s = lens * sqrt(rnd()); vec3 sharp = eye + d * focus / dot(d, f), from = eye + (r * cos(t) + u * sin(t)) * s; d = normalize(sharp - from); o = from + d * near; }
  vec3 flat2 = normalize(vec3(r.xy, 0.) + vec3(1e-6, 0., 0.)); mat3 rig = mat3(flat2, cross(vec3(0,0,1), flat2), vec3(0,0,1));
  vec3 sum = vec3(0.), left = vec3(1.), sweep = backdrop(uv * vec2(min(1., 1.7 * size.y / size.x), 1.)); bool straight = true; float tiny = reach * 2e-5, odds = -1., edge2 = clamp(reach * .0048, .00006 / max(scale, 1e-9), .0014 / max(scale, 1e-9)); if (scale <= 0.) edge2 = reach * .004;
  if (probe) { Hit hit; result = vec4(trace(o, d, tiny, reach * 1e3, false, hit) ? dot(o + d * hit.t - eye, f) : 0.); return; }
  for (int step = 0; step < 7; step++) {
    Hit hit; bool found = trace(o, d, tiny, reach * 1e3, false, hit); float ground = noFloor == 0 && d.z < -1e-5 ? (floorZ - o.z) / d.z : -1.;
    if (step == 0 && clip.xyz != vec3(0.)) { // Where the cut passes through solid material, show a filled face.
      float down = dot(clip.xyz, d), cut = (clip.w - dot(clip.xyz, o)) / down; if (down < 0. && cut > tiny && found && hit.back && cut < hit.t) { hit.t = cut; hit.n = hit.g = clip.xyz; } } bool floor2 = ground > tiny && ground < hit.t;
    if (step == 0 && fog > 0.) { // Colored air, read at a few random depths each pass.
      vec3 a = (low - o) / safe(d), b = (high - o) / safe(d), lo = min(a, b), hi = max(a, b); float s = max(max(lo.x, lo.y), max(lo.z, 0.)), e = min(min(hi.x, hi.y), min(hi.z, floor2 ? ground : hit.t));
      if (e > s) { float part = (e - s) / 12., at = s + part * rnd(); for (int i = 0; i < 12; i++) { vec4 v = volume(o + d * (at + part * float(i))); float keep = exp(-v.a * part * fog); sum += left * v.rgb * (1. - keep); left *= keep; } }
    }
    vec3 p, n, base, v = -d; float rough, metal = 0.;
    if (floor2) {
      p = o + d * ground; n = vec3(0,0,1); base = vec3(.25,.2515,.255); rough = .3;
      if (straight) { float far = smoothstep(1.1, 4.2, length(p.xy - aim.xy * ${free ? "1." : "0."}) / reach); if (rnd() < far) { sum += left * sweep; break; } left *= sweep / .36; }
    } else if (!found) { if (straight) { sum += left * sweep; break; }
      vec3 q = d * rig; vec4 k = lamps(q); float share = odds < 0. ? 1. : odds * odds / (odds * odds + k.a * k.a); sum += min(left * (room(q) + k.rgb * share), vec3(step > 1 ? 5. : 14.)); break; }
    else {
      p = o + d * hit.t; n = hit.n; Skin s = skin(hit); base = s.base; rough = s.rough; metal = s.metal;
      if (s.alpha < 1.) { // Thin clear plastic.
        float edge = .04 + .96 * pow(1. - abs(dot(n, d)), 5.);
        if (rnd() < edge) { o = p; d = reflect(d, n); straight = false; odds = -1.; } else { if (rnd() < s.alpha) left *= base; o = p + d * tiny; }
        continue;
      }
      sum += left * base * s.glow; if (s.glow > 0.) break;
      vec3 q = p * (scale > 0. ? scale : 1.); int shape = int(cell(solids, hit.id * 6 + 5).z + .5) >> 5;
      if (step == 0) { // Real edges are never sharp. Feel sideways just under the surface, and lean toward any face that ends there.
        float t = 6.2831853 * rnd(); Hit e; vec3 way = frame(hit.g) * vec3(cos(t), sin(t), 0.);
        if (trace(p - hit.g * edge2 * .3, way, tiny * .1, edge2, false, e) && e.back) { vec3 m = -e.n; if (dot(m, n) < .8 && dot(m, n) > -.5) { float w = 1. - e.t / edge2; n = normalize(n + m * w * w); } } }
      vec3 smooth2 = n; finish(s.kind, q, vec2(0.), n, base, rough);
      if (metal > .5 && s.kind == 0 && rough > .13) { // Turned metal keeps the fine rings that the tool left.
        float worn = fbm(q * 260.) - .5; rough = clamp(rough + worn * .1, .08, 1.);
        if (shape == 1) { vec4 X = cell(solids, hit.id * 6), Y = cell(solids, hit.id * 6 + 1), Z = cell(solids, hit.id * 6 + 2); vec3 axis = normalize(Z.xyz), out2 = X.xyz * dot(X, vec4(p, 1.)) / dot(X.xyz, X.xyz) + Y.xyz * dot(Y, vec4(p, 1.)) / dot(Y.xyz, Y.xyz); float far = length(out2), turned = abs(dot(hit.n, axis)), m = scale > 0. ? scale : 1.;
          if (turned > .9) n = normalize(n + out2 / max(far, 1e-9) * (noise(vec3(far * m * 11000., 3., 1.)) - .5) * .2); else n = normalize(n + axis * (noise(vec3(dot(p, axis) * m * 11000., 7., 2.)) - .5) * .13); } }
      else if (metal < .5) rough = clamp(rough + (fbm(q * 170.) - .5) * .1, .05, 1.);
      if (s.kind == 13) { // Woven fiber under a clear coat.
        float skin2 = .04 + .96 * pow(1. - max(dot(smooth2, v), 0.), 5.), pick = max(skin2, .25); if (rnd() < pick) { left *= skin2 / pick; n = smooth2; base = vec3(1.); metal = 1.; rough = .16; } else { left *= (1. - skin2) / (1. - pick); base = base * 1.7 + .004; metal = 1.; rough = .4; } }
      if (dot(n, d) > -.01) n = dot(smooth2, d) < -.01 ? smooth2 : hit.n;
    }
    straight = false; vec3 f0 = mix(vec3(.04), base, metal); float a = max(rough * rough, .004); o = p + (floor2 ? n : hit.g) * tiny * 4.;
    vec3 fres = f0 + (max(vec3(1. - rough), f0) - f0) * pow(1. - max(dot(n, v), 0.), 5.); float shine = mix(clamp(max(fres.r, max(fres.g, fres.b)), .2, .7), 1., metal);
    // One of the lamps, at a random spot on it. Both ways of finding a lamp share the work, so neither leaves sparks.
    float turn2 = rnd(); int which = turn2 < ODDS ? 0 : turn2 < ODDS + ODDR ? 1 : 2; vec2 half2 = which == 0 ? KEYS : which == 1 ? RIMS : SIDES; vec3 l = frame(normalize(which == 0 ? KEY : which == 1 ? RIM : SIDE)) * vec3((2. * rnd() - 1.) * half2.x, (2. * rnd() - 1.) * half2.y, 1.); vec4 k = lamps(normalize(l)); l = rig * normalize(l);
    if (k.a > 0. && dot(n, l) > 0. && (floor2 || dot(hit.g, l) > 0.)) { vec4 g = answer(n, v, l, base, f0, a, metal, shine); if (max(g.r, max(g.g, g.b)) > 0. && !blocked(o, l, tiny, reach * 1e3)) sum += min(left * g.rgb * k.rgb * k.a / (k.a * k.a + g.a * g.a), vec3(step > 0 ? 5. : 14.)); }
    // Then follow either the mirror or the diffuse light.
    if (rnd() < shine) d = reflect(-v, facing(n, v, a)); else d = around(n); if (!floor2 && dot(d, hit.g) <= 0.) break;
    vec4 g = answer(n, v, d, base, f0, a, metal, shine); if (g.a <= 0.) break; left *= g.rgb / g.a; odds = g.a;
    if (step > 1) { float go = clamp(max(left.r, max(left.g, left.b)), .05, .95); if (rnd() > go) break; left /= go; }
  }
  if (any(isnan(sum)) || any(isinf(sum))) sum = vec3(0.); sum = min(sum, vec3(14.)); float grey = dot(sum, vec3(.3333)); result = vec4(sum, grey * grey); // The square tells later how sure each pixel is.
}`;
  // Develops the light. Each pixel knows how much its passes disagreed, and borrows from neighbors only within that doubt, so real detail stays.
  const DEVELOP = `#version 300 es
precision highp float; in vec2 T; out vec4 result; uniform sampler2D from; uniform float share; uniform int blur; ${LIGHT}
ivec2 most; vec4 read(ivec2 at) { vec4 s = texelFetch(from, clamp(at, ivec2(0), most), 0) * share; float grey = dot(s.rgb, vec3(.3333)); return vec4(s.rgb, max(s.a - grey * grey, 0.) * share); }
void main() { most = textureSize(from, 0) - 1; ivec2 at = ivec2(T * vec2(most + 1)); vec4 own = read(at); vec3 c = own.rgb;
  if (blur > 0) { float doubt = own.a * 2., all = 0.; for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) doubt += read(at + ivec2(x, y)).a; doubt /= 11.;
    float floor3 = 1e-7 + dot(c, c) * 2e-6; vec3 sum = vec3(0.);
    for (int y = -blur; y <= blur; y++) for (int x = -blur; x <= blur; x++) { vec4 q = read(at + ivec2(x, y)); vec3 e = q.rgb - c; float w = exp(-dot(e, e) / (9. * (doubt + min(q.a, doubt * 4.)) + floor3) - float(x * x + y * y) / float(blur * blur + 1)) / (q.a + doubt * .5 + floor3); sum += q.rgb * w; all += w; }
    c = sum / all; }
  vec2 uv = T * 2. - 1.; c *= 1. - .1 * dot(uv, uv) * .5; result = vec4(agx(c * 1.55), 1.); }`;

  // Draws an object into a canvas, coarse while it moves and finer while it rests. Drag or use the arrow keys to orbit.
  function view(canvas, { volume, uniforms = "", passes = 160, yaw = -2.2, pitch = .5, distance = 2.05, aim: lift = .45 } = {}) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: false, preserveDrawingBuffer: true });
    if (!gl) throw new Error("WebGL 2 is unavailable.");
    if (!gl.getExtension("EXT_color_buffer_float")) throw new Error("This graphics chip cannot store light values.");
    if (!gl.getExtension("EXT_float_blend")) throw new Error("This graphics chip cannot add light values.");
    const tracer = program(gl, SCREEN, STUDIO(volume, uniforms)), film = program(gl, SCREEN, DEVELOP), array = gl.createVertexArray();
    let scene, low, high, target, done = 0, waiting, coarse = 2, moving = 0, last = 0, tiles = 1, tile = 0, values = {}, fog = 0, shown = 0;
    function size(width, height) {
      if (target?.width === width && target.height === height) return;
      if (target) { gl.deleteTexture(target.texture); gl.deleteFramebuffer(target.frame); }
      const texture = gl.createTexture(), frame = gl.createFramebuffer(); gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, width, height, 0, gl.RGBA, gl.FLOAT, null);
      for (const key of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, key, gl.NEAREST);
      gl.bindFramebuffer(gl.FRAMEBUFFER, frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
      target = { texture, frame, width, height };
    }
    function draw(now) {
      waiting = 0; if (!scene || !canvas.clientWidth || !canvas.clientHeight || gl.isContextLost()) return;
      const move = performance.now() - moving < 180, fine = Math.min(devicePixelRatio || 1, 1.5, 1400 / canvas.clientWidth), k = move ? fine / coarse : fine;
      const width = Math.round(canvas.clientWidth * k), height = Math.round(canvas.clientHeight * k);
      if (target?.width !== width || target.height !== height) { size(width, height); done = tile = 0; }
      const took = now - last; last = now;
      if (move) { tiles = 1; if (took > 70 && took < 400) coarse = Math.min(5, coarse + .5); else if (took < 24) coarse = Math.max(1, coarse - .25); }
      else if (done > 1 && !tile) { if (took > 90 && took < 2000) tiles = Math.min(24, tiles * 2); else if (took < 20 && tiles > 1) tiles /= 2; }
      gl.bindVertexArray(array); gl.bindFramebuffer(gl.FRAMEBUFFER, target.frame); gl.viewport(0, 0, width, height);
      if (!done && !tile) { gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); }
      const reach = Math.max(...sub(high, low)) / 2, far = reach * distance * Math.max(1, 1.25 * height / width), aim = [(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2] + (high[2] - low[2]) * lift];
      tracer.use(); scene.bind(tracer.at, 0); gl.uniform2f(tracer.at("size"), width, height); gl.uniform1i(tracer.at("pass"), done); gl.uniform1f(tracer.at("reach"), reach); gl.uniform1f(tracer.at("fog"), fog); gl.uniform1f(tracer.at("lens"), 0);
      gl.uniform3fv(tracer.at("low"), low.map((v) => v - reach * .35)); gl.uniform3fv(tracer.at("high"), high.map((v) => v + reach * .35)); gl.uniform3fv(tracer.at("aim"), aim);
      gl.uniform3f(tracer.at("eye"), aim[0] + far * 1.9 * Math.cos(pitch) * Math.sin(yaw), aim[1] + far * 1.9 * Math.cos(pitch) * Math.cos(yaw), aim[2] + far * 1.9 * Math.sin(pitch));
      for (const [name, value] of Object.entries(values)) if (Array.isArray(value)) gl[`uniform${value.length}fv`](tracer.at(name), value); else gl.uniform1f(tracer.at(name), value);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
      const count = Math.round(tiles), top = Math.round((height * tile) / count), end = Math.round((height * (tile + 1)) / count);
      gl.enable(gl.SCISSOR_TEST); gl.scissor(0, top, width, end - top); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.disable(gl.SCISSOR_TEST); gl.disable(gl.BLEND);
      tile++; if (tile >= count) { tile = 0; done++; }
      if (!tile) {
        if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
        gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, width, height); film.use(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, target.texture);
        gl.uniform1i(film.at("from"), 0); gl.uniform1f(film.at("share"), 1 / done); gl.uniform1i(film.at("blur"), done < 3 ? 1 : 3); gl.drawArrays(gl.TRIANGLES, 0, 3); shown = done; canvas.dataset.passes = done;
      }
      if (done < passes || move) waiting = requestAnimationFrame(draw);
    }
    const again = (moved) => { done = tile = 0; if (moved) moving = performance.now(); waiting ||= requestAnimationFrame(draw); };
    const orbit = (dx, dy) => { yaw += dx; pitch = Math.min(1.45, Math.max(.05, pitch + dy)); again(true); };
    const watch = new ResizeObserver(() => again()); watch.observe(canvas);
    canvas.addEventListener("pointerdown", (event) => canvas.setPointerCapture(event.pointerId));
    canvas.addEventListener("pointermove", (event) => { if (canvas.hasPointerCapture(event.pointerId)) orbit(event.movementX * .009, event.movementY * .009); });
    canvas.addEventListener("keydown", (event) => { const way = { ArrowLeft: [.14, 0], ArrowRight: [-.14, 0], ArrowUp: [0, .1], ArrowDown: [0, -.1] }[event.key]; if (way) { event.preventDefault(); orbit(...way); } });
    return {
      get passes() { return shown; },
      // `space` frames more than the object itself, such as the air around it.
      show(list, space) { scene?.free(); scene = load(gl, pack(list)); low = [0, 1, 2].map((a) => Math.min(...list.map((item) => item.low[a]))); high = [0, 1, 2].map((a) => Math.max(...list.map((item) => item.high[a]))); if (space) ({ low, high } = space); again(); },
      air(thickness, next = {}) { fog = thickness; values = next; again(); },
    };
  }

  const QUICK = [`#version 300 es
in vec3 pos, nrm, col; in vec2 mr; uniform mat4 full, pose; out vec3 P, N, C; out vec2 M; void main() { P = (pose * vec4(pos, 1.)).xyz; N = mat3(pose) * nrm; C = col; M = mr; gl_Position = full * vec4(P, 1.); }`, `#version 300 es
precision highp float; in vec3 P, N, C; in vec2 M; out vec4 result; uniform vec3 eye, mid; uniform vec4 clip; uniform float alpha; ${LIGHT}
void main() { if (dot(clip.xyz, P) > clip.w) discard; vec3 v = normalize(eye - P), n = normalize(N), base = pow(C, vec3(2.2)); if (dot(n, v) < 0.) n = -n;
  vec3 f0 = mix(vec3(.04), base, M.x), r = reflect(-v, n), x = normalize(vec3(eye.y - mid.y, mid.x - eye.x, 0.) * -1. + vec3(1e-6, 0., 0.)), y = cross(vec3(0,0,1), x); mat3 rig = mat3(x, y, vec3(0,0,1)); vec3 s = r * rig;
  vec3 sky = mix(vec3(.2), vec3(.5,.505,.515), n.z * .5 + .5), c = base * (1. - M.x) * sky; float rough = max(M.y, .25);
  c += lit(n, rig * normalize(vec3(-.42,.16,.88)), v, base, f0, rough, M.x) * vec3(7.6,7.4,7.1) + lit(n, rig * normalize(vec3(.86,.42,.34)), v, base, f0, rough, M.x) * vec3(1.6,1.7,1.85) + lit(n, rig * normalize(vec3(-.95,-.12,.26)), v, base, f0, rough, M.x) * vec3(.9);
  c += (f0 + (1. - f0) * pow(1. - max(dot(n, v), 0.), 5.) * (1. - M.y)) * (mix(vec3(.13), vec3(.32), smoothstep(-.3, .8, s.z)) + .5 * smoothstep(-.15, .95, s.y) * smoothstep(.95, .1, s.z)); result = vec4(agx(c * 1.55), 1.) * alpha; }`];
  const SWEEP = `#version 300 es
precision highp float; in vec2 T; out vec4 result; uniform vec2 size; ${LIGHT} void main() { vec2 at = T * 2. - 1., uv = at * vec2(size.x / size.y, 1.); result = vec4(agx(backdrop(uv * vec2(min(1., 1.7 * size.y / size.x), 1.)) * (1. - .05 * dot(at, at)) * 1.55), 1.); }`;
  const LINES = ["#version 300 es\nin vec3 pos, col; uniform mat4 full; out vec3 C; void main() { C = col; gl_Position = full * vec4(pos, 1.); }", "#version 300 es\nprecision mediump float; in vec3 C; out vec4 result; void main() { result = vec4(C, 1.); }"];
  const COPY = `#version 300 es
precision highp float; in vec2 T; out vec4 result; uniform sampler2D from; uniform int step1; ${"" /* Outlines whatever the mask covers. */}
void main() { ivec2 at = ivec2(T * vec2(textureSize(from, 0))); float own = texelFetch(from, at, 0).r, most = 0.; for (int y = -step1; y <= step1; y++) for (int x = -step1; x <= step1; x++) if (x * x + y * y <= step1 * step1 + 1) most = max(most, texelFetch(from, clamp(at + ivec2(x, y), ivec2(0), textureSize(from, 0) - 1), 0).r);
  float edge = own < .5 ? most : 0.; result = vec4(vec3(.10,.42,1.) * edge, edge); }`;
  function invert(m) {
    const out = new Float64Array(16), a = Array.from({ length: 4 }, (_, r) => [0, 1, 2, 3].map((c) => m[c * 4 + r]).concat([0, 1, 2, 3].map((c) => +(c === r))));
    for (let i = 0; i < 4; i++) { let best = i; for (let r = i; r < 4; r++) if (Math.abs(a[r][i]) > Math.abs(a[best][i])) best = r; [a[i], a[best]] = [a[best], a[i]]; const by = a[i][i] || 1e-30; for (let c = 0; c < 8; c++) a[i][c] /= by; for (let r = 0; r < 4; r++) if (r !== i) { const k = a[r][i]; for (let c = 0; c < 8; c++) a[r][c] -= k * a[i][c]; } }
    for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) out[c * 4 + r] = a[r][c + 4]; return out;
  }
  const times = (a, b) => { const out = new Float64Array(16); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) out[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return out; };

  // Photographs the scene of another viewer. It lies over that viewer's canvas, lets every click through, and uses the same camera.
  //   const photo = FranklinLight.photo(canvas, { unit: .001 });   // Meters per unit. Null when the browser cannot trace.
  //   photo?.show([{ pos, color }], solids);                       // When the shapes change.
  //   photo?.look({ proj, view, clip, lines, marks });             // On every draw. Column-major matrices.
  // A mesh may carry `solids`, which are traced with it, and `draft`: how many of its first triangles only stand in for those solids while things move.
  //   photo?.pose(i, matrix);                                      // Moves mesh i and its solids: three rows of four, or null to put it back.
  // While the camera moves, a quick picture with the same light stands in. When it rests, light is traced.
  function photo(host, { unit = 1, passes = 220, floor = true, up = "z" } = {}) {
    // Hosts that count y as up are turned to z up on the way in; their camera is turned the same way.
    const turn = (v) => { const from = v instanceof Float32Array ? v : new Float32Array(v); if (up !== "y") return from; const out = new Float32Array(from.length); for (let i = 0; i < from.length; i += 3) { out[i] = from[i]; out[i + 1] = -from[i + 2]; out[i + 2] = from[i + 1]; } return out; };
    if (!host?.parentElement || new URLSearchParams(location.search).get("photo") === "0") return null;
    const canvas = document.createElement("canvas"), gl = canvas.getContext("webgl2", { antialias: true, alpha: false, preserveDrawingBuffer: true });
    if (!gl || !gl.getExtension("EXT_color_buffer_float") || !gl.getExtension("EXT_float_blend")) return null;
    let tracer, film, quick, lines, copy, sweep;
    try { quick = program(gl, ...QUICK); sweep = program(gl, SCREEN, SWEEP); lines = program(gl, ...LINES); film = program(gl, SCREEN, DEVELOP); copy = program(gl, SCREEN, COPY); tracer = program(gl, SCREEN, STUDIO("", "", true)); } catch (error) { console.warn("Franklin Light:", error); return null; }
    canvas.className = "franklin-photo"; canvas.setAttribute("aria-hidden", "true"); canvas.style.cssText = "position:absolute;pointer-events:none;margin:0;border:0;padding:0;max-width:none;max-height:none;display:none"; host.after(canvas);
    const blank = gl.createVertexArray(), textures = {}, extra = gl.createBuffer(), extraColor = gl.createBuffer(), extraArray = gl.createVertexArray();
    let parts = [], raw = [], packed = null, scene = null, low = [0, 0, 0], high = [1, 1, 1], now = null, key = "", done = 0, tile = 0, tiles = 4, last = 0, waiting = 0, rest = 0, shown = 0, on = true, solidsNow = [];
    function target(name, width, height, format, type) {
      const old = textures[name]; if (old?.width === width && old.height === height) return old; if (old) { gl.deleteTexture(old.texture); gl.deleteFramebuffer(old.frame); }
      const texture = gl.createTexture(), frame = gl.createFramebuffer(); gl.bindTexture(gl.TEXTURE_2D, texture); gl.texImage2D(gl.TEXTURE_2D, 0, format, width, height, 0, gl.RGBA, type, null);
      for (const k of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, k, gl.NEAREST);
      gl.bindFramebuffer(gl.FRAMEBUFFER, frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0); return textures[name] = { texture, frame, width, height };
    }
    const attribute = (use, name, buffer, size) => { const at = gl.getAttribLocation(use.made, name); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, size, gl.FLOAT, false, 0, 0); };
    const fill = (values) => { const buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, values, gl.STATIC_DRAW); return buffer; };
    function fit() { // Lie exactly over the host.
      const [l, t, w, h] = [host.offsetLeft, host.offsetTop, host.clientWidth, host.clientHeight], style = getComputedStyle(host), layer = style.zIndex === "auto" ? "" : style.zIndex, place = `${l + host.clientLeft}|${t + host.clientTop}|${w}|${h}|${layer}|${style.borderRadius}`;
      if (canvas.dataset.place !== place) { canvas.dataset.place = place; Object.assign(canvas.style, { left: `${l + host.clientLeft}px`, top: `${t + host.clientTop}px`, width: `${w}px`, height: `${h}px`, zIndex: layer, borderRadius: style.borderRadius }); }
      return w && h;
    }
    function resize(k) { const width = Math.max(2, Math.round(host.clientWidth * k)), height = Math.max(2, Math.round(host.clientHeight * k)); if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; } return [width, height]; }
    const column = (m) => (m ? [m[0], m[4], m[8], 0, m[1], m[5], m[9], 0, m[2], m[6], m[10], 0, m[3], m[7], m[11], 1] : [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
    const fine = () => Math.min(devicePixelRatio || 1, 1.5, 1500 / host.clientWidth);
    function over(width, height) { // Selection outline, then guide lines.
      gl.disable(gl.DEPTH_TEST);
      if (now.marks?.length) {
        const mask = target("mask", width, height, gl.RGBA8, gl.UNSIGNED_BYTE); gl.bindFramebuffer(gl.FRAMEBUFFER, mask.frame); gl.viewport(0, 0, width, height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
        gl.bindVertexArray(extraArray); lines.use(); gl.uniformMatrix4fv(lines.at("full"), false, now.full); gl.bindBuffer(gl.ARRAY_BUFFER, extra); gl.bufferData(gl.ARRAY_BUFFER, now.marks, gl.STREAM_DRAW); attribute(lines, "pos", extra, 3); const c = gl.getAttribLocation(lines.made, "col"); gl.disableVertexAttribArray(c); gl.vertexAttrib3f(c, 1, 1, 1); gl.drawArrays(gl.TRIANGLES, 0, now.marks.length / 3);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null); copy.use(); gl.bindVertexArray(blank); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, mask.texture); gl.uniform1i(copy.at("from"), 0); gl.uniform1i(copy.at("step1"), Math.max(2, Math.round(2 * width / host.clientWidth))); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.disable(gl.BLEND);
      }
      if (now.lines?.pos.length) { gl.bindVertexArray(extraArray); lines.use(); gl.uniformMatrix4fv(lines.at("full"), false, now.full); gl.bindBuffer(gl.ARRAY_BUFFER, extra); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(now.lines.pos), gl.STREAM_DRAW); attribute(lines, "pos", extra, 3); gl.bindBuffer(gl.ARRAY_BUFFER, extraColor); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(now.lines.col), gl.STREAM_DRAW); attribute(lines, "col", extraColor, 3); gl.drawArrays(gl.LINES, 0, now.lines.pos.length / 3); }
    }
    function sketch() {
      if (!now || !fit()) return; const [width, height] = resize(fine());
      gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, width, height); gl.clear(gl.DEPTH_BUFFER_BIT); gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(blank); sweep.use(); gl.uniform2f(sweep.at("size"), width, height); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.enable(gl.DEPTH_TEST); quick.use(); gl.uniform3f(quick.at("mid"), (low[0] + high[0]) / 2, (low[1] + high[1]) / 2, 0);
      gl.uniformMatrix4fv(quick.at("full"), false, now.full); gl.uniform3fv(quick.at("eye"), now.eye); gl.uniform4fv(quick.at("clip"), now.clip);
      for (const clear of [false, true]) { if (clear) { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false); } for (const part of parts) if ((part.alpha < 1) === clear) { gl.bindVertexArray(part.array); gl.uniform1f(quick.at("alpha"), part.alpha); gl.uniformMatrix4fv(quick.at("pose"), false, column(raw[parts.indexOf(part)].pose)); gl.drawArrays(gl.TRIANGLES, 0, part.count); } }
      gl.depthMask(true); gl.disable(gl.BLEND); over(width, height); shown = 0; canvas.dataset.passes = 0; canvas.style.display = "block";
    }
    function step(time) {
      waiting = 0; if (!now || !on || document.hidden || gl.isContextLost() || !fit()) return;
      if (!packed) { packed = pack([...solidsNow, ...raw.flatMap((mesh) => (mesh.solids || []).map((item) => moved(item, mesh.pose)))], raw.map(traced)); scene?.free(); scene = load(gl, packed); }
      const k = fine(), width = Math.max(2, Math.round(host.clientWidth * k)), height = Math.max(2, Math.round(host.clientHeight * k)), sum = target("light", width, height, gl.RGBA32F, gl.FLOAT), took = time - last; last = time;
      if (took > 80 && took < 3000) tiles = Math.min(48, tiles * 1.6); else if (took < 22 && tiles > 1) tiles = Math.max(1, tiles / 1.25);
      if (!tile) count = Math.max(1, Math.round(tiles));
      gl.disable(gl.DEPTH_TEST); gl.bindVertexArray(blank); gl.bindFramebuffer(gl.FRAMEBUFFER, sum.frame); gl.viewport(0, 0, width, height); if (!done && !tile) { gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); }
      const reach = Math.max(...sub(high, low), 1e-9) / 2; tracer.use(); scene.bind(tracer.at, 0); gl.uniformMatrix4fv(tracer.at("back"), false, now.back); gl.uniform2f(tracer.at("size"), width, height); gl.uniform1i(tracer.at("pass"), done); gl.uniform1f(tracer.at("reach"), reach); gl.uniform1f(tracer.at("fog"), 0);
      gl.uniform3f(tracer.at("aim"), (low[0] + high[0]) / 2, (low[1] + high[1]) / 2, 0); gl.uniform1f(tracer.at("floorZ"), (now.floor ?? low[2]) - reach * 1e-4); gl.uniform1i(tracer.at("noFloor"), floor && now.floor !== false ? 0 : 1); gl.uniform1f(tracer.at("scale"), unit); gl.uniform4fv(tracer.at("clip"), now.clip);
      gl.uniform3fv(tracer.at("eye"), now.eye);
      if (!done && !tile) { // Focus on what the middle of the picture shows, about a third of the way into it.
        const spot = target("spot", 7, 7, gl.RGBA32F, gl.FLOAT), depths = new Float32Array(196); gl.viewport(0, 0, 7, 7); gl.uniform2f(tracer.at("size"), 7, 7); gl.uniform1i(tracer.at("pass"), -1); gl.uniform1f(tracer.at("lens"), 0); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.readPixels(0, 0, 7, 7, gl.RGBA, gl.FLOAT, depths);
        const hits = depths.filter((v, i) => i % 4 === 0 && v > 0).sort(); focus = hits[Math.floor(hits.length * .35)] || Math.hypot(...now.eye.map((v, i) => v - (low[i] + high[i]) / 2));
        gl.bindFramebuffer(gl.FRAMEBUFFER, sum.frame); gl.viewport(0, 0, width, height); gl.uniform2f(tracer.at("size"), width, height); gl.uniform1i(tracer.at("pass"), done);
      }
      gl.uniform1f(tracer.at("focus"), focus); gl.uniform1f(tracer.at("lens"), now.flat ? 0 : Math.min(focus * .0055, reach * .04));
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); const from = Math.round((height * tile) / count), to = Math.round((height * (tile + 1)) / count); gl.enable(gl.SCISSOR_TEST); gl.scissor(0, from, width, to - from); gl.drawArrays(gl.TRIANGLES, 0, 3); gl.disable(gl.SCISSOR_TEST); gl.disable(gl.BLEND);
      if (++tile >= count) {
        tile = 0; done++;
        if (done > 2 && (done < 24 || done % 4 === 0 || done === passes)) develop(sum);
      }
      if (done < passes) waiting = requestAnimationFrame(step);
    }
    // Shows the light gathered so far. The stored light stays untouched, so outlines can change without starting over.
    function develop(sum) {
      if (canvas.width !== sum.width || canvas.height !== sum.height) { canvas.width = sum.width; canvas.height = sum.height; }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, sum.width, sum.height); gl.disable(gl.DEPTH_TEST); film.use(); gl.bindVertexArray(blank); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, sum.texture); gl.uniform1i(film.at("from"), 0); gl.uniform1f(film.at("share"), 1 / done); gl.uniform1i(film.at("blur"), 3); gl.drawArrays(gl.TRIANGLES, 0, 3);
      over(sum.width, sum.height); shown = done; canvas.dataset.passes = done; canvas.style.display = "block";
    }
    // What the tracer sees of a mesh: everything but the draft, where the pose puts it.
    function traced(mesh) {
      const from = (mesh.draft || 0) * 9, by = mesh.pose, cut = (v) => (v && from ? v.slice(from) : v), out = { ...mesh, pos: cut(mesh.pos), nrm: cut(mesh.nrm), col: cut(mesh.col), mr: cut(mesh.mr) }; if (!by) return out;
      const turnBy = (v, w) => { const to = new Float32Array(v.length); for (let i = 0; i < v.length; i += 3) for (let r = 0; r < 3; r++) to[i + r] = by[r * 4] * v[i] + by[r * 4 + 1] * v[i + 1] + by[r * 4 + 2] * v[i + 2] + by[r * 4 + 3] * w; return to; };
      return { ...out, pos: turnBy(out.pos, 1), nrm: turnBy(out.nrm, 0) };
    }
    let count = 1, marking = "", focus = 1;
    const same = (a, b) => { if (a === b) return true; if (!a || !b || a.length !== b.length) return false; for (let i = 0; i < a.length; i++) if (a[i] !== b[i] && Math.abs(a[i] - b[i]) > 1e-6 * Math.abs(a[i])) return false; return true; };
    const print = (v) => (v?.length ? [v.length, v[0], v[1], v[2], v[v.length >> 1], v[v.length - 1], v[v.length - 2]].join() : "");
    function again() { done = tile = 0; clearTimeout(rest); cancelAnimationFrame(waiting); waiting = 0; if (!on || !now) return; sketch(); rest = setTimeout(() => { last = performance.now(); waiting ||= requestAnimationFrame(step); }, 170); }
    new ResizeObserver(again).observe(host); document.addEventListener("visibilitychange", () => { if (!document.hidden && now && on && done < passes) waiting ||= requestAnimationFrame(step); });
    canvas.addEventListener("webglcontextlost", () => { on = false; canvas.style.display = "none"; });
    return {
      canvas, get passes() { return shown; }, get on() { return on; },
      show(meshes, solids = []) {
        if (raw.length && !solids.length && !solidsNow.length && meshes.length === raw.length && meshes.every((mesh, i) => { const old = raw[i].from; return (mesh.alpha ?? 1) === (old.alpha ?? 1) && mesh.rough === old.rough && mesh.metal === old.metal && mesh.kind === old.kind && mesh.solids === old.solids && mesh.draft === old.draft && same(mesh.color, old.color) && same(mesh.pos, old.pos) && same(mesh.col, old.col) && same(mesh.mr, old.mr); })) return;
        for (const part of parts) { part.buffers.forEach((b) => gl.deleteBuffer(b)); gl.deleteVertexArray(part.array); }
        const numbers = (v) => (v instanceof Float32Array ? v : new Float32Array(v)); solidsNow = solids; packed = null;
        raw = meshes.filter((mesh) => mesh.pos?.length >= 9).map((mesh) => { const pos = turn(mesh.pos); return { ...mesh, from: mesh, pos, nrm: mesh.nrm ? turn(mesh.nrm) : soften(pos, mesh.crease) }; });
        low = [1e30, 1e30, 1e30]; high = [-1e30, -1e30, -1e30]; for (const { pos } of raw) for (let i = 0; i < pos.length; i++) { const a = i % 3; if (pos[i] < low[a]) low[a] = pos[i]; if (pos[i] > high[a]) high[a] = pos[i]; }
        for (const item of [...solids, ...raw.flatMap((mesh) => mesh.solids || [])]) for (let a = 0; a < 3; a++) { low[a] = Math.min(low[a], item.low[a]); high[a] = Math.max(high[a], item.high[a]); } if (low[0] > high[0]) { low = [-1, -1, 0]; high = [1, 1, 1]; }
        parts = raw.map((mesh) => {
          const count = mesh.pos.length / 3, array = gl.createVertexArray(); gl.bindVertexArray(array); const buffers = [fill(mesh.pos), fill(mesh.nrm)]; attribute(quick, "pos", buffers[0], 3); attribute(quick, "nrm", buffers[1], 3);
          const c = gl.getAttribLocation(quick.made, "col"), values = mesh.col ? numbers(mesh.col) : new Float32Array(mesh.pos.length).map((_, i) => (mesh.color || [.6, .6, .62])[i % 3]); buffers.push(fill(values)); gl.enableVertexAttribArray(c); gl.vertexAttribPointer(c, 3, gl.FLOAT, false, 0, 0);
          const mr = new Float32Array(count * 2); for (let i = 0; i < count; i++) { mr[i * 2] = mesh.mr ? mesh.mr[i * 3] : mesh.metal ?? 0; mr[i * 2 + 1] = mesh.mr ? mesh.mr[i * 3 + 1] : mesh.rough ?? .42; } buffers.push(fill(mr)); attribute(quick, "mr", buffers[3], 2);
          return { array, buffers, count, alpha: mesh.alpha ?? 1 };
        });
        key = ""; if (now) again();
      },
      pose(i, by) { const mesh = raw[i]; if (!mesh || same(mesh.pose, by) || (!mesh.pose && !by)) return; mesh.pose = by ? [...by] : null; packed = null; key = ""; },
      // New positions for mesh i, such as one frame of a motion.
      move(i, pos, nrm) { const part = parts[i]; if (!part || pos.length !== part.count * 3) return; pos = turn(pos); nrm = turn(nrm); raw[i] = { ...raw[i], from: {}, pos: Float32Array.from(pos), nrm: Float32Array.from(nrm) }; [pos, nrm].forEach((v, k) => { gl.bindBuffer(gl.ARRAY_BUFFER, part.buffers[k]); gl.bufferData(gl.ARRAY_BUFFER, v, gl.DYNAMIC_DRAW); }); packed = null; key = ""; },
      look({ proj, view, clip = [0, 0, 0, 0], lines: guides = null, marks = null, floor: level }) {
        if (up === "y") { view = times(view, [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1]); if (marks) marks = turn(marks); if (guides) guides = { pos: turn(guides.pos), col: guides.col }; }
        const full = times(proj, view), id = [...full, ...clip].map((v) => v.toPrecision(7)).join() + level, mark = `${print(marks)}|${print(guides?.pos)}|${print(guides?.col)}`; if (!on || (id === key && mark === marking)) return;
        const moved = id !== key, back = invert(full), eye = invert(view); key = id; marking = mark; now = { full, back, eye: [eye[12], eye[13], eye[14]], clip, marks, lines: guides, floor: level, flat: Math.abs(proj[15]) > .5 };
        if (moved) again(); else if (shown && textures.light) develop(textures.light); else sketch();
      },
      set(next) { on = Boolean(next); canvas.style.display = on ? "" : "none"; if (on) { key = ""; again(); } else { clearTimeout(rest); cancelAnimationFrame(waiting); waiting = 0; } },
      free() { this.set(false); scene?.free(); canvas.remove(); },
    };
  }

  globalThis.FranklinLight = { version: VERSION, LIGHT, TRACE, stuff, solid, solids, hullFaces, pack, load, soften, basics, build, place, join, objects, define(id, object) { objects[id] = object; }, view, photo };
})();
