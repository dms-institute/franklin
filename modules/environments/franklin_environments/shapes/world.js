// The same recipes, felt instead of seen: what a walker bumps into, what a
// click lands on, and what a ball rolls over. Nothing here is a second,
// simplified copy of a shape, so an edited recipe is felt as soon as it is set.

import { pieces, toFunction } from './shapes.js';
import { chain, placed } from './engine.js';

const local = (P, q) => { const [A, B, C] = P, x = q[0] - A[3], y = q[1] - B[3], z = q[2] - C[3]; return [A[0] * x + B[0] * y + C[0] * z, A[1] * x + B[1] * y + C[1] * z, A[2] * x + B[2] * y + C[2] * z]; };
const turned = (P, v) => P.map(r => r[0] * v[0] + r[1] * v[1] + r[2] * v[2]);
const unit = v => { const l = Math.hypot(...v) || 1; return v.map(x => x / l); };
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const slope = (f, p, e = 1e-4) => unit([0, 1, 2].map(i => { const a = p.slice(), b = p.slice(); a[i] += e; b[i] -= e; return f(...a) - f(...b); }));
const TAU = 2 * Math.PI, LOOK = []; for (let i = 0; i < 26; i++) { const z = 1 - (i + .5) / 13, r = Math.sqrt(1 - z * z), a = i * 2.399963; LOOK.push([r * Math.cos(a), r * Math.sin(a), z]); }

/** A shape as a hand or ball feels it: weave too fine and too low to touch is left out, as in physics.py. */
export function feel(r) {
  const out = { ...r, ...(r.of ? { of: Array.isArray(r.of) ? r.of.map(feel) : feel(r.of) } : {}) }; if (r.op !== 'waves') return out;
  const kept = r.terms.filter(t => !(TAU / Math.hypot(t[1], t[2], t[3]) < .02 && Math.abs(t[0]) < .0021)); if (!kept.length) return out.of;
  out.terms = kept; delete out.rates; return out;
}

/** The room with round holes cut in the table: one change to one recipe. */
export function withHoles(room, holes) {
  return { ...room, holes, objects: room.objects.map(o => {
    if (o.id !== 'table') return o;
    const [top, ...rest] = o.parts, whole = top.recipe.op === 'difference' ? top.recipe.of[0] : top.recipe;
    const cut = holes.map(h => ({ op: 'cylinder', radius_m: h.radius_m, height_m: 0.2, axis: 'z', centre: [h.x, h.y, room.table_top_m] }));
    return { ...o, parts: [{ ...top, recipe: cut.length ? { op: 'difference', of: [whole, ...cut] } : whole }, ...rest] };
  }) };
}

export class World {
  /** pose is shared with the drawing engine, so both follow the same moves. */
  constructor(room, pose = {}) { this.pose = pose; this.made = new Map(); this.set(room); }
  set(room) {
    this.room = room; this.solids = [];
    for (const object of room.objects) for (const part of object.parts) for (const piece of pieces(feel(part.recipe))) {
      const key = JSON.stringify(piece.recipe); let f = this.made.get(key); if (!f) this.made.set(key, f = toFunction(piece.recipe));
      this.solids.push({ object, f, piece, lo: piece.bounds[0], hi: piece.bounds[1], home: placed(object.at, object.turn) });
    }
  }
  place(s) { const from = this.pose[s.object.id] || s.home; if (s.from !== from) { s.from = from; s.P = chain(from, s.piece.place); } return s.P; }
  /** Nearest surface: { d, solid }. Objects named in skip are ignored. */
  near(q, skip) {
    let d = 1e9, solid = null;
    for (const s of this.solids) {
      if (skip && skip.has(s.object.id)) continue;
      const p = local(this.place(s), q), [a, b, c] = p, { lo, hi } = s, X = Math.max(lo[0] - a, 0, a - hi[0]), Y = Math.max(lo[1] - b, 0, b - hi[1]), Z = Math.max(lo[2] - c, 0, c - hi[2]), out = Math.sqrt(X * X + Y * Y + Z * Z);
      if (out >= d) continue; const v = out > .05 ? out : s.f(a, b, c); if (v < d) { d = v; solid = s; }
    }
    return { d, solid };
  }
  /** First thing along a ray, or null. */
  ray(from, along, far = 9, skip) {
    for (let t = 0, i = 0; t < far && i < 300; i++) { const q = from.map((v, k) => v + along[k] * t), n = this.near(q, skip); if (n.d < 4e-4) return { at: q, t, object: n.solid.object, local: local(this.pose[n.solid.object.id] || n.solid.home, q) }; t += n.d; }
    return null;
  }
  /** Slide a standing body out of whatever it has walked into. */
  keepOut(x, y, wide = 0.2, skip) {
    for (let k = 0; k < 4; k++) {
      let worst = 0, push = null;
      for (const z of [.26, .5, .72, 1.0, 1.35, 1.6]) {
        const n = this.near([x, y, z], skip); if (wide - n.d <= worst) continue;
        const P = this.place(n.solid), g = turned(P, slope(n.solid.f, local(P, [x, y, z]), 1e-3)); const l = Math.hypot(g[0], g[1]); if (l < .1) continue;
        worst = wide - n.d; push = [g[0] / l * worst, g[1] / l * worst];
      }
      if (!push) break; x += push[0]; y += push[1];
    }
    const [X, Y] = this.room.size_m; return [Math.min(X - wide, Math.max(wide, x)), Math.min(Y - wide, Math.max(wide, y))];
  }
  /** Where a ball presses into each nearby shape: the lowest value of the recipe on the ball's own surface. */
  touches(c, r) {
    const out = [];
    for (const s of this.solids) {
      if (s.object.id === 'ball') continue; const P = this.place(s), p = local(P, c);
      if ([0, 1, 2].some(i => p[i] < s.lo[i] - r || p[i] > s.hi[i] + r)) continue;
      if (s.f(...p) >= r) continue; const g0 = slope(s.f, p); let best = null;
      for (const d of [g0.map(v => -v), ...LOOK]) { const v = s.f(p[0] + d[0] * r, p[1] + d[1] * r, p[2] + d[2] * r); if (!best || v < best.v) best = { v, d }; }
      for (let i = 0, step = .3; i < 14; i++) {
        const q = p.map((v, k) => v + best.d[k] * r), g = slope(s.f, q), along = dot(g, best.d), d = unit(best.d.map((v, k) => v - step * (g[k] - along * v))), v = s.f(...p.map((a, k) => a + d[k] * r));
        if (v < best.v) best = { v, d }; else step *= .5;
      }
      if (best.v < 0) out.push({ deep: -best.v, normal: turned(P, slope(s.f, p.map((v, k) => v + best.d[k] * r))), arm: turned(P, best.d.map(v => v * r)), object: s.object.id });
    }
    return out;
  }
}

/** A solid ball. Bounce, grip and weight are declared, not measured. */
export class Ball {
  constructor(world, r, { bounce = .5, grip = .5 } = {}) { Object.assign(this, { world, r, bounce, grip, v: [0, 0, 0], w: [0, 0, 0], quiet: 0, deepest: 0 }); this.at = [0, 0, 1]; this.R = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]; }
  drop(at) { this.at = at.slice(); this.v = [0, 0, 0]; this.w = [0, 0, 0]; this.quiet = 0; }
  step(dt) {
    if (this.quiet > .4) return; const h = 1 / 480; this.spare = Math.min((this.spare || 0) + dt, .05);
    for (; this.spare >= h; this.spare -= h) this.tick(h);
  }
  tick(h) {
    const { v, w, at, r } = this; v[2] -= 9.81 * h; for (let i = 0; i < 3; i++) at[i] += v[i] * h;
    let held = false, drag = .5;
    for (const t of this.world.touches(at, r)) {
      held = true; if (t.object === 'carpet') drag = 9; this.deepest = Math.max(this.deepest, t.deep); const n = t.normal, u = cross(w, t.arm).map((q, i) => q + v[i]), into = dot(u, n);
      if (into < 0) {
        const j = -into * (1 + (into < -.25 ? (t.object === 'carpet' ? .15 : this.bounce) : 0)); for (let i = 0; i < 3; i++) v[i] += n[i] * j;
        const side = u.map((q, i) => q - n[i] * into), s = Math.hypot(...side);
        if (s > 1e-6) { const k = Math.min(this.grip * j, s * 2 / 7), f = side.map(q => -q / s * k), spin = cross(t.arm, f); for (let i = 0; i < 3; i++) { v[i] += f[i]; w[i] += spin[i] * 2.5 / (r * r); } }
      }
      const out = Math.max(0, t.deep - 1e-4) * .6; for (let i = 0; i < 3; i++) at[i] += n[i] * out;
    }
    if (held) { const k = Math.exp(-drag * h); for (let i = 0; i < 3; i++) { w[i] *= k; v[i] *= k; } } // rolling loses a little speed
    const s = Math.hypot(...w); if (s > 1e-6) { const a = s * h, k = w.map(q => q / s), c = Math.cos(a), sn = Math.sin(a); this.R = [0, 1, 2].map(j => { const e = [0, 1, 2].map(i => this.R[i][j]), x = cross(k, e), d = dot(k, e) * (1 - c); return e.map((q, i) => q * c + x[i] * sn + k[i] * d); }); const C = this.R; this.R = [0, 1, 2].map(i => [C[0][i], C[1][i], C[2][i]]); }
    this.quiet = held && Math.hypot(...v) < .02 && s * r < .02 ? this.quiet + h : 0;
  }
  pose() { return this.R.map((q, i) => [...q, this.at[i]]); }
}
