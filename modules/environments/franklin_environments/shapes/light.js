// The bounced light of a room: writes the input of light.cpp, and unpacks its answer.
import { pieces, toShader } from './shapes.js';
import { SKY } from './engine.js';

const linear = h => [1, 3, 5].map(i => { const v = parseInt(h.slice(i, i + 2), 16) / 255; return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
const f = v => { const s = String(+(+v).toPrecision(8)); return (/[.e]/.test(s) ? s : s + '.') + 'f'; };
const mixed = (m) => { const a = linear(m.colour), b = m.dark || m.second ? linear(m.dark || m.second) : a, k = { wood: .4, planks: .4, stripes: .3, rug: .25, leaf: .25, glaze: .25, painting: 0 }[m.kind] || 0; return a.map((v, i) => v * (1 - k) + b[i] * k); };
export const LAMP = [9, 6.2, 3.4];

/** C++ text describing the room for light.cpp: [shapes.inc, sky.inc]. */
export function source(room) {
  const code = [], table = []; let n = 0; const v3 = a => `vec3(${a.map(f)})`;
  for (const o of room.objects) for (const p of o.parts) for (const q of pieces(p.recipe)) {
    if (p.material.kind === 'glow') continue; // the lamp's bulb is a light, not a blocker
    code.push('static ' + toShader(q.recipe, 'march', 'f' + n, .0004).replace(/(\d\.\d*(?:e[-+]?\d+)?|\d+e[-+]?\d+)(?![\w.])/g, '$1f'));
    const c = Math.cos(o.turn || 0), s = Math.sin(o.turn || 0), A = o.pose || [[c, -s, 0, o.at[0]], [s, c, 0, o.at[1]], [0, 0, 1, o.at[2]]], m = A.flatMap(r => [0, 1, 2, 3].map(j => r[0] * q.place[0][j] + r[1] * q.place[1][j] + r[2] * q.place[2][j] + (j === 3 ? r[3] : 0)));
    table.push(`{f${n++},${v3(q.bounds[0])},${v3(q.bounds[1])},{${m.map(f)}},${v3(mixed(p.material))},${f(p.material.through || 0)}}`);
  }
  const s = room.sun, l = Math.hypot(...s.towards);
  return [code.join('\n') + `\nstatic const Piece PIECES[]={${table.join(',\n')}};\n`,
    `static const vec3 ROOM=${v3(room.size_m)},sun=${v3(s.towards.map(v => v / l))},sunC=${v3(s.colour.map(v => v * s.power))},lamp=${v3(room.lamp_at)},lampC=${v3(LAMP.map(v => v * .05))};\n`
    + 'static ' + SKY.replace(/vec2/g, 'V2').replace(/\bc\+=/g, 'c=c+').replace('length(d.xy)', 'sqrt(d.x*d.x+d.y*d.y)').replace(/(\d*\.\d+|\d+\.\d*|\d+e-\d+)(?![\w.])/g, '$1f')];
}
/** Half-size numbers in, textures-ready arrays out. */
export function unpack(size, bytes) {
  const h = new Uint16Array(bytes), n = size[0] * size[1] * size[2], out = [0, 1, 2].map(() => new Float32Array(n * 4));
  const real = v => { const e = v >> 10 & 31, m = v & 1023, s = v & 32768 ? -1 : 1; return s * (e ? (1 + m / 1024) * 2 ** (e - 15) : m * 2 ** -24); };
  for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) for (let k = 0; k < 4; k++) out[c][i * 4 + k] = real(h[i * 12 + c * 4 + k]);
  return { size, data: out };
}
