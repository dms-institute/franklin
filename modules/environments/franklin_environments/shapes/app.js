// The page: walk about, cut holes, drop a ball, replay the arm.
import { Engine, placed, fromQuat } from './engine.js';
import { World, Ball, withHoles } from './world.js';
import { robotPose, REST } from './robot.js';

const $ = id => document.getElementById(id), HOLE = 0.055;
const lerp = (a, b, u) => a + (b - a) * u;

export async function start({ room, light, chore, options = {} }) {
  const canvas = $('view'), en = new Engine(canvas, room, { light, scale: options.scale || .75, clothRate: 10, keep: options.keep });
  en.exposure = 2.6;
  const world = new World(room, en.pose), ball = new Ball(world, 0.033), things = Object.fromEntries(room.objects.map(o => [o.id, o]));
  const eye = { at: [0.75, 0.6, 1.58], yaw: .72, pitch: -.14, fov: 1.05 }, keys = new Set(), stick = { x: 0, y: 0 };
  const S = { en, world, ball, eye, holes: [], tool: 'look', replay: null, open: 0, wantOpen: 0, draw: 0, wantDraw: 0, times: [], auto: options.auto ?? true, edits: [] };
  const say = t => { $('say').textContent = t; clearTimeout(say.t); say.t = setTimeout(() => $('say').textContent = '', 6000); };

  // -- where the moving things are ----------------------------------------
  const rest = () => {
    Object.assign(en.pose, robotPose(room, REST, .03)); delete en.pose.mug; delete en.pose.drawer;
  };
  const drawer = m => { const [x, y, z] = things.drawer.at; en.pose.drawer = placed([x - m, y, z]); };
  const door = a => { en.pose.door = placed(things.door.at, a); };
  rest(); door(0); drawer(0); ball.drop(things.ball.at); en.pose.ball = ball.pose();

  // -- edits ---------------------------------------------------------------
  /** One change to the recipe. Sight and touch are both rebuilt from it. */
  S.setHoles = holes => {
    const t0 = performance.now(), next = withHoles(room, holes); S.holes = holes; en.setRoom(next); world.set(next); ball.quiet = 0;
    const edit = { felt_ms: performance.now() - t0, seen_ms: null }; S.edits.push(edit); S.waiting = { t0, edit };
  };
  S.cut = (x, y) => {
    const X = Math.max(-.44, Math.min(.44, x)), Y = Math.max(-.19, Math.min(.19, y));
    if (S.holes.length >= 12) return say('Twelve holes is the limit. Mend the table to start again.');
    S.setHoles([...S.holes, { x: X, y: Y, radius_m: HOLE }]); say('Cut. Now drop the ball through it.');
  };
  S.drop = (x, y) => { ball.drop([things.table.at[0] + x, things.table.at[1] + y, room.table_top_m + .38]); };
  S.play = () => { if (!chore) return; S.replay = { t: 0 }; S.wantDraw = 0; say('Playing back a recorded MuJoCo run: contact and friction only.'); };
  S.stop = () => { S.replay = null; rest(); drawer(S.draw = 0); };
  const replay = dt => {
    const r = S.replay; r.t += dt; const f = Math.min(r.t * 60, chore.frames.length - 1), i = Math.min(Math.floor(f), chore.frames.length - 2), u = f - i, a = chore.frames[i], b = chore.frames[i + 1];
    Object.assign(en.pose, robotPose(room, a.q.map((v, k) => lerp(v, b.q[k], u)), lerp(a.f[0], b.f[0], u))); drawer(S.draw = lerp(a.drawer, b.drawer, u));
    en.pose.mug = fromQuat(a.mug.slice(0, 3).map((v, k) => lerp(v, b.mug[k], u)), a.mug.slice(3).map((v, k) => lerp(v, b.mug[3 + k], u)));
    if (r.t > chore.frames.length / 60 + 2) S.stop();
  };

  // -- controls ------------------------------------------------------------
  const setTool = t => { S.tool = t; for (const b of document.querySelectorAll('[data-tool]')) b.setAttribute('aria-pressed', b.dataset.tool === t); canvas.style.cursor = t === 'look' ? 'grab' : 'crosshair'; if (t === 'cut') say('Click the table top.'); if (t === 'ball') say('Click the table to drop the ball there.'); };
  const press = { door: () => { S.wantOpen = S.wantOpen ? 0 : 1.15; }, drawer: () => { if (!S.replay) S.wantDraw = S.wantDraw ? 0 : .22; }, mend: () => { S.setHoles([]); say('The table is whole again.'); }, arm: () => S.replay ? S.stop() : S.play(), about: () => { $('panel').hidden = !$('panel').hidden; $('about').setAttribute('aria-expanded', !$('panel').hidden); } };
  for (const b of document.querySelectorAll('[data-tool]')) b.onclick = () => setTool(b.dataset.tool);
  for (const [k, f] of Object.entries(press)) $(k).onclick = f;
  S.pick = (px, py) => {
    const w = canvas.clientWidth, h = canvas.clientHeight, t = Math.tan(eye.fov / 2), a = (2 * px / w - 1) * t * w / h, b = (1 - 2 * py / h) * t, c = Math.cos(eye.pitch), s = Math.sin(eye.pitch), C = Math.cos(eye.yaw), Z = Math.sin(eye.yaw);
    const d = [c * C + a * Z - b * s * C, c * Z - a * C - b * s * Z, s + b * c], l = Math.hypot(...d); return world.ray(eye.at, d.map(v => v / l), 9, new Set(['ball']));
  };
  const act = (x, y) => {
    if (S.tool === 'look') return; const hit = S.pick(x, y); if (!hit || hit.object.id !== 'table') return say(hit ? `That is the ${hit.object.title.toLowerCase()}. Click the table top.` : 'Click the table top.');
    if (S.tool === 'cut') S.cut(hit.local[0], hit.local[1]); else S.drop(hit.local[0], hit.local[1]);
  };
  let drag = null;
  canvas.onpointerdown = e => { drag = { x: e.clientX, y: e.clientY, far: 0 }; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = e => { if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; drag.far += Math.abs(dx) + Math.abs(dy); drag.x = e.clientX; drag.y = e.clientY; eye.yaw += dx * .0042; eye.pitch = Math.max(-1.35, Math.min(1.2, eye.pitch + dy * .0042)); };
  canvas.onpointerup = e => { if (drag && drag.far < 6) act(e.offsetX, e.offsetY); drag = null; };
  canvas.onpointercancel = () => { drag = null; };
  const pad = $('pad'), nub = pad.firstElementChild, lean = e => { const r = pad.getBoundingClientRect(), x = (e.clientX - r.left) / r.width * 2 - 1, y = (e.clientY - r.top) / r.height * 2 - 1, l = Math.max(1, Math.hypot(x, y)); stick.x = x / l; stick.y = -y / l; nub.style.transform = `translate(${stick.x * 28}px,${-stick.y * 28}px)`; };
  pad.onpointerdown = e => { pad.setPointerCapture(e.pointerId); lean(e); }; pad.onpointermove = e => { if (pad.hasPointerCapture(e.pointerId)) lean(e); }; pad.onpointerup = pad.onpointercancel = () => { stick.x = stick.y = 0; nub.style.transform = ''; };
  const named = { ArrowUp: 'w', ArrowDown: 's', ArrowLeft: 'a', ArrowRight: 'd' };
  addEventListener('keydown', e => { if (e.ctrlKey || e.metaKey || e.altKey) return; const k = named[e.key] || e.key.toLowerCase(); if ('wasdqe'.includes(k) && k.length === 1) { keys.add(k); if (named[e.key]) e.preventDefault(); } if (e.repeat) return; if (k === '1') setTool('look'); if (k === '2') setTool('cut'); if (k === '3') setTool('ball'); });
  addEventListener('keyup', e => keys.delete(named[e.key] || e.key.toLowerCase())); addEventListener('blur', () => keys.clear());

  // -- time ----------------------------------------------------------------
  const soft = new Set(['ball', 'mug', 'carpet']), glide = [0, 0];
  S.advance = dt => {
    const has = k => keys.has(k) ? 1 : 0, f = has('w') - has('s') + stick.y, s = has('d') - has('a') + stick.x, C = Math.cos(eye.yaw), Z = Math.sin(eye.yaw), l = Math.max(1, Math.hypot(f, s)), k = 1 - Math.exp(-dt * 10);
    eye.yaw += (has('q') - has('e')) * dt * 1.6; glide[0] += ((C * f + Z * s) / l * 1.5 - glide[0]) * k; glide[1] += ((Z * f - C * s) / l * 1.5 - glide[1]) * k;
    if (Math.hypot(...glide) > .01) { const [x, y] = world.keepOut(eye.at[0] + glide[0] * dt, eye.at[1] + glide[1] * dt, .2, soft); eye.at[0] = x; eye.at[1] = y; }
    if (S.open !== S.wantOpen) { S.open += Math.sign(S.wantOpen - S.open) * Math.min(Math.abs(S.wantOpen - S.open), dt * 1.1); door(S.open); }
    if (S.replay) replay(dt); else if (S.draw !== S.wantDraw) { S.draw += Math.sign(S.wantDraw - S.draw) * Math.min(Math.abs(S.wantDraw - S.draw), dt * .4); drawer(S.draw); }
    if (ball.quiet <= .4) { ball.step(dt); en.pose.ball = ball.pose(); if (ball.at[2] < -1) ball.drop(things.ball.at); }
  };
  S.fit = () => { const w = innerWidth, h = innerHeight, k = Math.min(devicePixelRatio || 1, 1.5, Math.sqrt(2073600 / (w * h))); en.resize(w * k, h * k); };
  // Hold a steady rate: change how many pixels are worked out, never what is drawn.
  const steady = () => {
    const t = S.times.slice(-45).sort((a, b) => a - b), mid = t[t.length >> 1]; $('rate').textContent = `${Math.round(1000 / mid)} frames a second · ${en.size[2]}×${en.size[3]}`;
    if (!S.auto || S.times.length < 45) return; if (mid > 18.5 && en.scale > .4) en.scale = Math.max(.4, en.scale * .88); else if (mid < 11 && en.scale < 1) en.scale = Math.min(1, en.scale * 1.08); else return; S.times.length = 0; S.fit();
  };
  await en.ready(u => { $('bar').style.transform = `scaleX(${u})`; }); S.fit(); addEventListener('resize', S.fit); setTool('look'); $('wait').hidden = true;
  let last = performance.now(), n = 0;
  const frame = now => {
    const gone = Math.max(0, now - last); last = now; if (gone < 250) S.times.push(gone); if (S.times.length > 240) S.times.splice(0, 120);
    S.advance(Math.min(gone / 1000, .05)); en.render(eye, now / 1000);
    if (S.waiting && !en.next) { S.waiting.edit.seen_ms = performance.now() - S.waiting.t0; S.waiting = null; }
    if (++n % 45 === 0) steady(); if (!options.held) requestAnimationFrame(frame);
  };
  S.frame = frame; requestAnimationFrame(frame); return S;
}
