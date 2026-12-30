// node light.mjs room.json out-folder [rays] [passes] [rays in the last pass] : bakes light.bin and light.json
import fs from 'fs'; import path from 'path'; import { execFileSync } from 'child_process'; import { source } from './light.js'; import { robotPose, REST } from './robot.js';
const [file, out, rays = 128, passes = 5, last = 2048] = process.argv.slice(2), here = path.dirname(new URL(import.meta.url).pathname), room = JSON.parse(fs.readFileSync(file)), pose = robotPose(room, REST);
for (const o of room.objects) if (pose[o.id]) o.pose = pose[o.id];
const work = path.join(out, 'light-work'), size = room.size_m.map(v => Math.round(v / .1)); fs.mkdirSync(work, { recursive: true });
source(room).forEach((t, i) => fs.writeFileSync(path.join(work, ['shapes.inc', 'sky.inc'][i]), t));
execFileSync('g++', ['-O3', '-march=native', '-ffast-math', '-std=c++17', '-pthread', '-I', work, path.join(here, 'light.cpp'), '-o', path.join(work, 'light')], { stdio: 'inherit' });
const t = Date.now(), raw = execFileSync(path.join(work, 'light'), [rays, passes, ...size, last].map(String), { maxBuffer: 1 << 28, stdio: ['ignore', 'pipe', 'inherit'] }), f = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length)), h = new Uint16Array(f.length);
const half = v => { const s = v < 0 ? 32768 : 0, a = Math.abs(v); if (a < 6.1e-5) return s | Math.round(a * 2 ** 24); const e = Math.floor(Math.log2(a)), m = Math.round((a / 2 ** e - 1) * 1024); return s | (e + 15) * 1024 + m; };
f.forEach((v, i) => h[i] = half(v)); fs.writeFileSync(path.join(out, 'light.bin'), Buffer.from(h.buffer)); fs.writeFileSync(path.join(out, 'light.json'), JSON.stringify({ size, rays: +last, passes: +passes }));
console.log('baked', size.join('x'), 'in', ((Date.now() - t) / 1000).toFixed(1), 's');
