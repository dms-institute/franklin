// Turns the drawing recipes of `photoreal.py` into shapes Franklin Light can trace.
// Round and boxed work stays exact: a turned part is a stack of true cones, not a
// ring of flats. Only outlines, threads with a visible lead and curved skins become
// triangles. Lengths in a recipe are millimetres in the part's own frame.
(() => {
  "use strict";
  const DRAFT_SIDES = 20, TAU = Math.PI * 2;
  const hypot = Math.hypot;
  const less = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const unit = (a) => { const l = hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
  const EYE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0];

  // Studio's surface classes, as finishes of Franklin Light.
  const FINISH = [0, 7, 6, 12, 0, 14, 0, 0, 8, 0];
  function finish(cls, r = 0.5, g = 0.5, b = 0.5) {
    cls = Math.round(cls);
    // Class 7 is both woven carbon and circuit board. Board is colored, carbon is not.
    if (cls === 7) return Math.max(r, g, b) - Math.min(r, g, b) > 0.09 ? 15 : 13;
    return FINISH[cls] ?? 0;
  }

  // ---- triangles ----
  class Mesh {
    constructor() { this.pos = []; this.nrm = []; }
    tri(a, b, c, n, m = n, o = n) {
      const face = cross(less(b, a), less(c, a));
      if (hypot(...face) < 1e-12) return;
      if (!n) n = m = o = unit(face);
      // Keep corners counterclockwise as seen from outside.
      if (face[0] * n[0] + face[1] * n[1] + face[2] * n[2] < 0) { [b, c] = [c, b]; [m, o] = [o, m]; }
      this.pos.push(...a, ...b, ...c); this.nrm.push(...n, ...m, ...o);
    }
    quad(a, b, c, d, na, nb = na, nc = na, nd = na) { this.tri(a, b, c, na, nb, nc); this.tri(a, c, d, na, nc, nd); }
  }

  const area = (p) => { let s = 0; for (let i = 0; i < p.length; i++) { const [x, y] = p[i], [X, Y] = p[(i + 1) % p.length]; s += x * Y - X * y; } return s / 2; };
  const tidy = (p) => p.filter((q, i) => { const o = p[(i + p.length - 1) % p.length]; return hypot(q[0] - o[0], q[1] - o[1]) > 1e-6; });

  // Fills an outline with holes by cutting ears. Outline counterclockwise, holes clockwise. Gives triples of points.
  function fill(outline, holes) {
    const want = [outline, ...holes].reduce((s, p) => s + area(p), 0), got = ears(outline, holes);
    return Math.abs(got.reduce((s, t) => s + area(t), 0) - want) < 1e-6 * Math.abs(want) + 1e-9 ? got : bands([outline, ...holes]);
  }
  // Any set of loops, cut into level bands. More triangles than ears, but nothing can confuse it.
  function bands(loops) {
    const edges = loops.flatMap((p) => p.map((a, i) => [a, p[(i + 1) % p.length]])).filter(([a, b]) => a[1] !== b[1]).map(([a, b]) => (a[1] < b[1] ? [a, b] : [b, a]));
    const levels = [...new Set(edges.flatMap(([a, b]) => [a[1], b[1]]))].sort((a, b) => a - b), out = [];
    const x = ([a, b], y) => a[0] + (y - a[1]) / (b[1] - a[1]) * (b[0] - a[0]);
    for (let i = 0; i + 1 < levels.length; i++) {
      const lo = levels[i], hi = levels[i + 1], mid = (lo + hi) / 2;
      const cut = edges.filter(([a, b]) => a[1] <= lo && b[1] >= hi).sort((p, q) => x(p, mid) - x(q, mid));
      for (let k = 0; k + 1 < cut.length; k += 2) {
        const [l, r] = [cut[k], cut[k + 1]], a = [x(l, lo), lo], b = [x(r, lo), lo], c = [x(r, hi), hi], d = [x(l, hi), hi];
        for (const t of [[a, b, c], [a, c, d]]) if (area(t) > 1e-12) out.push(t);
      }
    }
    return out;
  }
  function ears(outline, holes) {
    let ring = outline.slice();
    const right = (h) => h.reduce((best, q, i) => (q[0] > h[best][0] ? i : best), 0);
    const turn = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    const inside = (p, a, b, c) => turn(a, b, p) >= 0 && turn(b, c, p) >= 0 && turn(c, a, p) >= 0;
    for (const hole of holes.slice().sort((a, b) => b[right(b)][0] - a[right(a)][0])) {
      const start = right(hole), m = hole[start];
      let reach = Infinity, at = -1, hit = null;
      for (let i = 0; i < ring.length; i++) {
        const a = ring[i], b = ring[(i + 1) % ring.length];
        if ((a[1] > m[1]) === (b[1] > m[1])) continue;
        const x = a[0] + (m[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0]);
        if (x >= m[0] - 1e-9 && x < reach) { reach = x; hit = [x, m[1]]; at = a[0] > b[0] ? i : (i + 1) % ring.length; }
      }
      if (at < 0) continue;
      // Any corner that blocks the way to that end of the edge is nearer, so go there instead.
      const [p, q, r] = m[1] < ring[at][1] ? [m, hit, ring[at]] : [m, ring[at], hit];
      let least = Infinity;
      const goal = ring[at];
      ring.forEach((c, i) => {
        if (c === goal || c[0] < m[0] || !inside(c, p, q, r)) return;
        const before = ring[(i + ring.length - 1) % ring.length], after = ring[(i + 1) % ring.length];
        if (turn(before, c, after) > 0) return;
        const lean = Math.abs(c[1] - m[1]) / (c[0] - m[0] + 1e-12);
        if (lean < least) { least = lean; at = i; }
      });
      // A corner where an earlier bridge landed is in the ring twice. Leave from the copy that faces this hole.
      for (let i = 0; i < ring.length; i++) {
        const c = ring[i], before = ring[(i + ring.length - 1) % ring.length], after = ring[(i + 1) % ring.length];
        if (c !== ring[at]) continue;
        const l = turn(before, c, m) > 0, k = turn(c, after, m) > 0;
        if (turn(before, c, after) > 0 ? l && k : l || k) { at = i; break; }
      }
      ring = [...ring.slice(0, at + 1), ...hole.slice(start), ...hole.slice(0, start + 1), ...ring.slice(at)];
    }
    const out = [], left = ring.map((_, i) => i);
    let i = 0, idle = 0;
    while (left.length > 3 && idle < left.length) {
      const n = left.length, A = left[(i + n - 1) % n], B = left[i % n], C = left[(i + 1) % n], a = ring[A], b = ring[B], c = ring[C];
      let ear = turn(a, b, c) > 1e-12;
      if (ear) for (const k of left) {
        const p = ring[k];
        if (k === A || k === B || k === C || (p[0] === a[0] && p[1] === a[1]) || (p[0] === b[0] && p[1] === b[1]) || (p[0] === c[0] && p[1] === c[1])) continue;
        if (inside(p, a, b, c)) { ear = false; break; }
      }
      const flat = Math.abs(turn(a, b, c)) <= 1e-12;
      if (ear || flat) { if (ear) out.push([a, b, c]); left.splice(i % n, 1); idle = 0; i = i % left.length; } else { i = (i + 1) % n; idle++; }
    }
    if (left.length === 3) out.push(left.map((k) => ring[k]));
    return out;
  }

  // A smooth sheet over a grid of points. Neighbors share normals; `close` joins the last column to the first.
  function sheet(mesh, rows, close, out) {
    const H = rows.length, W = rows[0].length, at = (i, j) => rows[i][close ? (j + W) % W : j], cols = close ? W : W - 1;
    const n = rows.map((row) => row.map(() => [0, 0, 0]));
    const add = (i, j, f) => { const v = n[i][close ? (j + W) % W : j]; v[0] += f[0]; v[1] += f[1]; v[2] += f[2]; };
    for (let i = 0; i < H - 1; i++) for (let j = 0; j < cols; j++) {
      const f = cross(less(at(i + 1, j + 1), at(i, j)), less(at(i + 1, j), at(i, j + 1)));
      add(i, j, f); add(i + 1, j, f); add(i, j + 1, f); add(i + 1, j + 1, f);
    }
    const N = (i, j) => { const v = unit(n[i][close ? (j + W) % W : j]); return out ? v : v.map((x) => -x); };
    for (let i = 0; i < H - 1; i++) for (let j = 0; j < cols; j++) mesh.quad(at(i, j), at(i, j + 1), at(i + 1, j + 1), at(i + 1, j), N(i, j), N(i, j + 1), N(i + 1, j + 1), N(i + 1, j));
  }

  // Points round a path, without twist.
  function sleeve(path, r, sides, loop) {
    const rows = []; let u = null;
    path.forEach((p, i) => {
      const a = path[i ? i - 1 : loop ? path.length - 1 : 0], b = path[i < path.length - 1 ? i + 1 : loop ? 0 : i], d = unit(less(b, a));
      if (!u) u = unit(cross(d, Math.abs(d[2]) < 0.9 ? [0, 0, 1] : [1, 0, 0]));
      const k = u[0] * d[0] + u[1] * d[1] + u[2] * d[2]; u = unit([u[0] - k * d[0], u[1] - k * d[1], u[2] - k * d[2]]);
      const v = cross(d, u), row = [];
      for (let j = 0; j < sides; j++) { const c = Math.cos(j / sides * TAU) * r, s = Math.sin(j / sides * TAU) * r; row.push([0, 1, 2].map((q) => p[q] + u[q] * c + v[q] * s)); }
      rows.push(row);
    });
    if (loop) rows.push(rows[0]);
    return rows;
  }

  // ---- print ----
  // Letters as pen strokes on a grid four wide and six high. Two digits make a point.
  const PEN = Object.fromEntries(`A 0004264440:0242|B 00063645443303:3342413000|C 4536160501103041|D 00062644422000|E 46060040:0333|F 460600:0333|G 45361605011030414323
H 0006:4046:0343|I 2026:1636:1030|J 4641301001|K 0006:4602:2440|L 060040|M 0006234640|N 00064046|O 010516364541301001|P 00063645443303|Q 010516364541301001:2240|R 00063645443303:2340
S 453616050413334241301001|T 0646:2026|U 060110304146|V 062046|W 0610243046|X 0046:0640|Y 062346:2320|Z 06460040|0 010516364541301001|1 152620:1030|2 05163645440040|3 051636454433:1333:334241301001
4 30360242|5 460603334241301001|6 4536160501103041423303|7 064610|8 13040516364544331302011030414233|9 0110304145361605041343|. 2021|, 2110|- 1333|+ 0343:2125|/ 0046|: 2122:2425|= 0242:0444|× 1235:1532|( 36242230|) 16242210|% 0046:0506:4041|_ 0040`
    .split(/[|\n]/).map((glyph) => [glyph[0], glyph.slice(2).split(":").map((line) => line.match(/../g).map((q) => [+q[0], +q[1]]))]));
  // Lays a flat pen line of width `w` along points, with sharp corners. `map` puts it on the surface; a wide line on a round one is split into `lanes`.
  function stroke(mesh, line, w, map, lanes = 1) {
    const loop = line.length > 3 && hypot(line[0][0] - line.at(-1)[0], line[0][1] - line.at(-1)[1]) < 1e-9, p = loop ? line.slice(0, -1) : line, n = p.length;
    const way = (i) => { const a = p[(i + n) % n], b = p[(i + 1 + n) % n], l = hypot(b[0] - a[0], b[1] - a[1]) || 1; return [(b[0] - a[0]) / l, (b[1] - a[1]) / l]; };
    const side = p.map((q, i) => {
      const a = loop || i ? way(i - 1) : way(0), b = loop || i < n - 1 ? way(i) : a, d = Math.max(0.3, 1 + a[0] * b[0] + a[1] * b[1]), m = [-(a[1] + b[1]) / d * w / 2, (a[0] + b[0]) / d * w / 2];
      const past = loop || (i && i < n - 1) ? 0 : (i ? 1 : -1) * w * 0.35, e = [q[0] + b[0] * past, q[1] + b[1] * past];
      return [[e[0] + m[0], e[1] + m[1]], [e[0] - m[0], e[1] - m[1]]];
    });
    for (let i = 0; i < (loop ? n : n - 1); i++) { const [a, d] = side[i], [b, c] = side[(i + 1) % n], mix = (u, v, t) => [u[0] + (v[0] - u[0]) * t, u[1] + (v[1] - u[1]) * t];
      for (let k = 0; k < lanes; k++) { const s = k / lanes, t = (k + 1) / lanes, q = [mix(a, d, s), mix(b, c, s), mix(b, c, t), mix(a, d, t)].map(map); mesh.quad(...q.map((v) => v[0]), ...q.map((v) => v[1])); }
    }
  }
  const FLAT = ([x, y]) => [[x, y, 0], [0, 0, 1]];
  // Along a shaft of radius `bend` that lies along x, round a shaft of radius `roll` that lies along y, or along a circle of radius `ring` on a flat face.
  const wrap = (bend, ring, roll) => (roll ? ([x, y]) => { const c = Math.cos(x / roll), s = Math.sin(x / roll); return [[s * roll, y, c * roll], [s, 0, c]]; } : bend ? ([x, y]) => { const c = Math.cos(y / bend), s = Math.sin(y / bend); return [[x, s * bend, c * bend], [0, s, c]]; } : ring ? ([x, y]) => { const a = x / ring; return [[Math.sin(a) * (ring + y), Math.cos(a) * (ring + y), 0], [0, 0, 1]]; } : FLAT);
  // Short pieces, so that a line can follow a round surface.
  const finely = (line, most) => line.flatMap((a, i) => { const b = line[i + 1]; if (!b) return [a]; const k = Math.ceil(hypot(b[0] - a[0], b[1] - a[1]) / most); return Array.from({ length: Math.max(1, k) }, (_, j) => [a[0] + (b[0] - a[0]) * j / k, a[1] + (b[1] - a[1]) * j / k]); });

  // ---- recipe steps ----
  // Each gives `real` triangles that are always shown, `solids` that are traced, and `draft` triangles that stand in for the solids while things move.
  const STEPS = {
    // A turned profile [[r, z], ...], closed, material inside.
    lathe({ p: given }, light) {
      const p = area(given) < 0 ? given.slice().reverse() : given, draft = new Mesh(), rings = [];
      p.forEach(([r, z], i) => {
        const [R, Z] = p[(i + 1) % p.length];
        if (r < 1e-9 && R < 1e-9) return;
        const n = unit([Z - z, r - R, 0]);
        for (let j = 0; j < DRAFT_SIDES; j++) {
          const [c, s, C, S] = [Math.cos(j / DRAFT_SIDES * TAU), Math.sin(j / DRAFT_SIDES * TAU), Math.cos((j + 1) / DRAFT_SIDES * TAU), Math.sin((j + 1) / DRAFT_SIDES * TAU)];
          const a = [n[0] * c, n[0] * s, n[1]], b = [n[0] * C, n[0] * S, n[1]];
          draft.quad([r * c, r * s, z], [r * C, r * S, z], [R * C, R * S, Z], [R * c, R * s, Z], a, b, b, a);
        }
        const wide = Math.max(r, R);
        if (Math.abs(Z - z) < 1e-6) rings.push([[wide, 0, 0, 0, 0, wide, 0, 0, 0, 0, wide * 1e-3, z], [1, 1, 5, Math.min(r, R) / wide]]);
        else { const up = Z > z, low = up ? z : Z, a = up ? r : R, b = up ? R : r; rings.push([[wide, 0, 0, 0, 0, wide, 0, 0, 0, 0, Math.abs(Z - z), low], [a / wide, b / wide, up ? 0 : 8, 0]]); }
      });
      return { draft, solids: (move, mat) => rings.map(([m, form]) => light.solid(1, light.join(move, m), form, mat, [-1, -1, 0], [1, 1, 1])) };
    },
    // The same, with soft shading along the profile: domes, seals, molded knobs.
    turn({ p: given, n = 56 }) {
      const p = area(given) < 0 ? given.slice().reverse() : given, real = new Mesh(), edge = p.map(([r, z], i) => { const [R, Z] = p[(i + 1) % p.length]; return unit([Z - z, r - R, 0]); });
      p.forEach(([r, z], i) => {
        const [R, Z] = p[(i + 1) % p.length], e = edge[i]; if (r < 1e-9 && R < 1e-9) return;
        const soft = (o) => (o[0] * e[0] + o[1] * e[1] > 0.72 ? unit([o[0] + e[0], o[1] + e[1], 0]) : e), a = soft(edge[(i + p.length - 1) % p.length]), b = soft(edge[(i + 1) % p.length]);
        for (let j = 0; j < n; j++) {
          const [c, s, C, S] = [Math.cos(j / n * TAU), Math.sin(j / n * TAU), Math.cos((j + 1) / n * TAU), Math.sin((j + 1) / n * TAU)];
          real.quad([r * c, r * s, z], [r * C, r * S, z], [R * C, R * S, Z], [R * c, R * s, Z], [a[0] * c, a[0] * s, a[1]], [a[0] * C, a[0] * S, a[1]], [b[0] * C, b[0] * S, b[1]], [b[0] * c, b[0] * s, b[1]]);
        }
      });
      return { real };
    },
    box({ c, h, k = 0 }, light) {
      const draft = new Mesh(), at = (x, y, z) => [c[0] + x * h[0], c[1] + y * h[1], c[2] + z * h[2]];
      for (let a = 0; a < 3; a++) for (const s of [-1, 1]) {
        const n = [0, 0, 0]; n[a] = s;
        const q = (u, v) => { const e = [0, 0, 0]; e[a] = s; e[(a + 1) % 3] = u; e[(a + 2) % 3] = v; return at(...e); };
        draft.quad(q(-1, -1), q(1, -1), q(1, 1), q(-1, 1), n);
      }
      return { draft, solids: (move, mat) => light.solids.box(move, less(c, h), c.map((v, i) => v + h[i]), mat, k) };
    },
    ball({ c, r }, light) {
      const draft = new Mesh(), size = typeof r === "number" ? [r, r, r] : r, rows = [];
      for (let i = 0; i <= 6; i++) { const a = -Math.PI / 2 + i / 6 * Math.PI, row = []; for (let j = 0; j < 12; j++) row.push([c[0] + Math.cos(a) * Math.cos(j / 12 * TAU) * size[0], c[1] + Math.cos(a) * Math.sin(j / 12 * TAU) * size[1], c[2] + Math.sin(a) * size[2]]); rows.push(row); }
      sheet(draft, rows, true, true);
      return { draft, solids: (move, mat) => light.solids.ball(move, c, size, mat) };
    },
    // An outline with holes, pushed from z0 to z1. `k` cuts the edges. `n` repeats a slice of the outline round the axis.
    prism({ p, holes = [], z: [z0, z1], k: high = 0, low = high, n = 1, soft = 0.78 }) {
      const real = new Mesh(); let outline = p;
      if (n > 1) { outline = []; for (let i = 0; i < n; i++) { const c = Math.cos(i / n * TAU), s = Math.sin(i / n * TAU); for (const [x, y] of p) outline.push([x * c - y * s, x * s + y * c]); } }
      const round = ([x, y, r]) => { const m = Math.max(20, Math.min(64, Math.round(10 * Math.sqrt(r)) * 2)); return Array.from({ length: m }, (_, i) => [x + r * Math.cos(i / m * TAU), y + r * Math.sin(i / m * TAU)]); };
      const loops = [outline, ...holes.map((h) => (typeof h[0] === "number" ? round(h) : h))].map(tidy);
      loops.forEach((loop, i) => { if ((area(loop) > 0) !== (i === 0)) loop.reverse(); });
      const inset = [low, high].map((k, end) => loops.map((loop) => {
        const N = loop.length, side = loop.map((a, i) => { const b = loop[(i + 1) % N], l = hypot(b[0] - a[0], b[1] - a[1]); return [(b[1] - a[1]) / l, (a[0] - b[0]) / l]; }), cut = [];
        for (let i = 0; i < N; i++) {
          const a = loop[i], b = loop[(i + 1) % N], n0 = side[(i + N - 1) % N], n1 = side[i], n2 = side[(i + 1) % N];
          const mix = (u, v) => (u[0] * v[0] + u[1] * v[1] > soft ? unit([u[0] + v[0], u[1] + v[1], 0]) : [v[0], v[1], 0]), na = mix(n0, n1), nb = mix(n2, n1);
          const miter = (u, v, q) => { const d = Math.max(0.35, 1 + u[0] * v[0] + u[1] * v[1]); return [q[0] - (u[0] + v[0]) / d * k, q[1] - (u[1] + v[1]) / d * k]; };
          const A = k ? miter(n0, n1, a) : a, B = k ? miter(n1, n2, b) : b; cut.push(A);
          if (end) real.quad([...a, z0 + low], [...b, z0 + low], [...b, z1 - k], [...a, z1 - k], na, nb, nb, na);
          if (k) for (const [z, s] of [[z0, -1], [z1, 1]].slice(end, end + 1)) { const t = (q) => unit([q[0], q[1], s]); real.quad([...a, z - s * k], [...b, z - s * k], [...B, z], [...A, z], t(na), t(nb), t(nb), t(na)); }
        }
        return cut;
      }));
      // Gears and rings, with points all the way round: straight from the outline to the bore. Everything else: cut ears.
      const one = loops.length < 2 || (loops.length === 2 && holes[0].length === 3 && typeof holes[0][0] === "number" && hypot(holes[0][0], holes[0][1]) < 1e-6);
      for (const [end, k] of [[0, low], [1, high]]) {
      const [rim, ...bores] = inset[end], angle = one && rim.map(([x, y]) => Math.atan2(y, x)); let faces;
      if (one && angle.every((a, i) => { let d = angle[(i + 1) % angle.length] - a; if (d < -Math.PI) d += TAU; return d >= -1e-9 && d < (holes.length ? 0.4 : 2.4); })) {
        const r = loops.length < 2 ? 0 : Math.max(0, holes[0][2] + k), ring = rim; faces = [];
        ring.forEach((a, i) => { const j = (i + 1) % ring.length, b = ring[j], A = [Math.cos(angle[i]) * r, Math.sin(angle[i]) * r], B = [Math.cos(angle[j]) * r, Math.sin(angle[j]) * r]; faces.push([A, a, b]); if (r) faces.push([A, b, B]); });
      } else faces = fill(rim, bores);
      for (const [a, b, c] of faces) { const z = end ? z1 : z0; real.tri([...a, z], [...b, z], [...c, z], [0, 0, end ? 1 : -1]); }
      }
      return { real };
    },
    // A hexagon across flats `af` with the corners turned off at 30 degrees, bored `r`.
    hex({ af, z: [z0, z1], r = 0, top = 1, low = 1 }) {
      const real = new Mesh(), m = 72, half = af / 2, face = half * 0.95, tan = Math.tan(Math.PI / 6), at = (i) => { const a = i / m * TAU, off = ((a + Math.PI / 6) % (Math.PI / 3)) - Math.PI / 6; return [a, half / Math.cos(off)]; };
      const p = (a, R, z) => [Math.cos(a) * R, Math.sin(a) * R, z];
      for (let i = 0; i < m; i++) {
        const [a, R] = at(i), [b, S] = at(i + 1), middle = Math.round((a + b) / 2 / (Math.PI / 3)) * Math.PI / 3, n = [Math.cos(middle), Math.sin(middle), 0];
        const t = (Q, on) => (on ? (Q - face) * tan : 0);
        real.quad(p(a, R, z0 + t(R, low)), p(b, S, z0 + t(S, low)), p(b, S, z1 - t(S, top)), p(a, R, z1 - t(R, top)), n);
        for (const [z, s, on] of [[z0, -1, low], [z1, 1, top]]) {
          const N = [0, 0, s], e = on ? face : 0, tilt = (g) => unit([Math.cos(g) * tan, Math.sin(g) * tan, s]);
          if (on) real.quad(p(a, R, z - s * t(R, 1)), p(b, S, z - s * t(S, 1)), p(b, face, z), p(a, face, z), tilt(a), tilt(b), tilt(b), tilt(a));
          real.quad(p(a, r, z), p(a, e || R, z), p(b, e || S, z), p(b, r, z), N);
        }
        if (r) { const u = [-Math.cos(a), -Math.sin(a), 0], v = [-Math.cos(b), -Math.sin(b), 0]; real.quad(p(a, r, z0), p(b, r, z0), p(b, r, z1), p(a, r, z1), u, v, v, u); }
      }
      return { real };
    },
    // A screw thread from z0 to z1. `f` lists one pitch as [part of the pitch, radius]. With `h` it climbs as a true helix, otherwise the turns are rings.
    thread({ f, pitch, z: [z0, z1], h = 0, inside = 0 }, light) {
      const draft = new Mesh(), long = z1 - z0, big = Math.max(...f.map((q) => q[1]));
      if (h) {
        const real = new Mesh(), around = 28, turns = Math.ceil(long / pitch) + 1;
        for (let k = 0; k < f.length; k++) {
          const [u, r] = f[k], [U, R] = k + 1 < f.length ? f[k + 1] : [f[0][0] + 1, f[0][1]], len = hypot((U - u) * pitch, R - r), nr = (U - u) * pitch / len, nz = (r - R) / len;
          for (let i = -around; i < turns * around; i++) {
            const a = i / around * TAU, b = (i + 1) / around * TAU, za = z0 + i / around * pitch, zb = z0 + (i + 1) / around * pitch, hold = (z) => Math.max(z0, Math.min(z1, z));
            const q = (g, R_, z) => [Math.cos(g) * R_, Math.sin(g) * R_, hold(z)], n = (g) => [Math.cos(g) * nr, Math.sin(g) * nr, nz];
            real.quad(q(a, r, za + u * pitch), q(b, r, zb + u * pitch), q(b, R, zb + U * pitch), q(a, R, za + U * pitch), n(a), n(b), n(b), n(a));
          }
        }
        return { real };
      }
      const count = Math.max(1, Math.round(long / pitch)), step = long / count, cones = [];
      for (let i = 0; i < count; i++) f.forEach(([u, r], k) => { const [U, R] = k + 1 < f.length ? f[k + 1] : [f[0][0] + 1, f[0][1]], a = Math.max(z0, z0 + (i + u) * step), b = Math.min(z1, z0 + (i + U) * step); if (b - a > 1e-6) cones.push([a, b, r, R]); });
      for (let j = 0; j < DRAFT_SIDES; j++) { const a = j / DRAFT_SIDES * TAU, b = (j + 1) / DRAFT_SIDES * TAU, s = inside ? -1 : 1, n = [Math.cos(a) * s, Math.sin(a) * s, 0], m = [Math.cos(b) * s, Math.sin(b) * s, 0]; draft.quad([Math.cos(a) * big, Math.sin(a) * big, z0], [Math.cos(b) * big, Math.sin(b) * big, z0], [Math.cos(b) * big, Math.sin(b) * big, z1], [Math.cos(a) * big, Math.sin(a) * big, z1], n, m, m, n); }
      return { draft, solids: (move, mat) => cones.map(([a, b, r, R]) => { const w = Math.max(r, R); return light.solid(1, light.join(move, [w, 0, 0, 0, 0, w, 0, 0, 0, 0, b - a, a]), [r / w, R / w, inside ? 8 : 0, 0], mat, [-1, -1, 0], [1, 1, 1]); }) };
    },
    // Round stock along a path: wires, springs, rings.
    wire({ p, r, loop = 0, sides = 12 }) {
      const real = new Mesh(), rows = sleeve(p, r, sides, loop); sheet(real, rows, true, true);
      if (!loop) for (const [row, c, d] of [[rows[0], p[0], less(p[0], p[1])], [rows.at(-1), p.at(-1), less(p.at(-1), p.at(-2))]]) { const n = unit(d); row.forEach((a, j) => real.tri(c, a, row[(j + 1) % row.length], n)); }
      return { real };
    },
    coil({ r, wire, pitch, turns, z = 0, sides = 10 }) {
      const n = Math.max(8, Math.round(turns * 28)), p = Array.from({ length: n + 1 }, (_, i) => { const a = i / 28 * TAU; return [r * Math.cos(a), r * Math.sin(a), z + i / 28 * pitch]; });
      return STEPS.wire({ p, r: wire, sides });
    },
    // Flat lines on a surface: copper runs, printed frames. `l` is a list of lines, `w` their width.
    ink({ l, w, bend = 0 }) {
      const real = new Mesh(), map = wrap(bend); for (const line of l) stroke(real, bend ? finely(line, bend * 0.07) : line, w, map, bend ? Math.ceil(w / bend / 0.07) : 1);
      return { real };
    },
    // Printed words, centered. `h` is the height of a capital, `wide` the room there is.
    text({ s, h, wide = 0, bold = 0.85, bend = 0, ring = 0, roll = 0 }) {
      const real = new Mesh(), words = [...s.toUpperCase()], step = (c) => (c === " " ? 3.2 : ".,:".includes(c) ? 2.6 : 5.6), full = words.reduce((sum, c) => sum + step(c), 0) - 1.6, k = Math.min(h / 6, wide ? wide / full : 1e9), map = wrap(bend, ring, roll), round = bend || ring || roll;
      let x = -full / 2;
      for (const c of words) {
        const slim = ".,:".includes(c) ? -1.5 : 0;
        for (const line of PEN[c] || []) { const at = line.map(([a, b]) => [(x + a + slim) * k, (b - 3) * k]); stroke(real, round ? finely(at, round * (ring ? 0.12 : 0.07)) : at, bold * k, map, round && !ring ? Math.ceil(bold * k / round / 0.07) : 1); }
        x += step(c);
      }
      return { real };
    },
    // A smooth skin through rings of points, closed round, with flat ends.
    skin({ g }) {
      const real = new Mesh(); sheet(real, g, true, true);
      for (const [row, near] of [[g[0], g[1]], [g.at(-1), g.at(-2)]]) { const c = [0, 1, 2].map((i) => row.reduce((s, q) => s + q[i], 0) / row.length), o = [0, 1, 2].map((i) => near.reduce((s, q) => s + q[i], 0) / near.length), n = unit(less(c, o)); row.forEach((a, j) => real.tri(c, a, row[(j + 1) % row.length], n)); }
      return { real };
    },
  };

  const shape = (light, by, a) => light.join(by, [a, 0, 0, 0, 0, a, 0, 0, 0, 0, a, 0]);

  // ---- the whole recipe, once, in the part's own frame ----
  const made = new WeakMap();
  function expand(recipe) {
    if (made.has(recipe)) return made.get(recipe);
    const light = globalThis.FranklinLight, mats = recipe.m.map((m) => light.stuff(m));
    const paint = recipe.m.map((m) => [[1, 3, 5].map((i) => parseInt(m.color.slice(i, i + 2), 16) / 255), [m.metal || 0, m.rough ?? 0.5, m.kind || 0]]);
    const parts = { draft: { pos: [], nrm: [], col: [], mr: [] }, real: { pos: [], nrm: [], col: [], mr: [] } }, solids = [];
    const lay = (to, mesh, by, [color, mr]) => {
      for (let i = 0; i < mesh.pos.length; i += 3) {
        for (let r = 0; r < 3; r++) {
          to.pos.push(by[r * 4] * mesh.pos[i] + by[r * 4 + 1] * mesh.pos[i + 1] + by[r * 4 + 2] * mesh.pos[i + 2] + by[r * 4 + 3]);
          to.nrm.push(by[r * 4] * mesh.nrm[i] + by[r * 4 + 1] * mesh.nrm[i + 1] + by[r * 4 + 2] * mesh.nrm[i + 2]);
        }
        to.col.push(...color); to.mr.push(...mr);
      }
    };
    for (const step of recipe.s) {
      const got = STEPS[step.o](step, light), mat = mats[step.m];
      for (const by of step.t || [EYE]) {
        if (got.draft) lay(parts.draft, got.draft, by, paint[step.m]);
        if (got.real) lay(parts.real, got.real, by, paint[step.m]);
        if (got.solids) for (const one of got.solids(by, mat)) solids.push(one);
      }
    }
    const both = (k) => Float32Array.from([...[parts.draft, parts.real]].flatMap((p) => p[k]));
    const out = { pos: both("pos"), nrm: both("nrm"), col: both("col"), mr: both("mr"), solids, draft: parts.draft.pos.length / 9 };
    made.set(recipe, out);
    return out;
  }

  // The recipe where an instance stands. `m` is three rows of four, in metres.
  function place(recipe, m) {
    const light = globalThis.FranklinLight, base = expand(recipe), by = shape(light, m, 1e-3);
    const pos = new Float32Array(base.pos.length), nrm = new Float32Array(base.nrm.length);
    for (let i = 0; i < pos.length; i += 3) for (let r = 0; r < 3; r++) {
      pos[i + r] = by[r * 4] * base.pos[i] + by[r * 4 + 1] * base.pos[i + 1] + by[r * 4 + 2] * base.pos[i + 2] + by[r * 4 + 3];
      nrm[i + r] = m[r * 4] * base.nrm[i] + m[r * 4 + 1] * base.nrm[i + 1] + m[r * 4 + 2] * base.nrm[i + 2];
    }
    return { pos, nrm, col: base.col, mr: base.mr, skins: true, draft: base.draft,
      solids: base.solids.map((s) => light.solid(s.shape, light.join(by, s.move), s.form, s.mat, ...s.own, s.planes)) };
  }
  // How much there is to trace, so a crowded scene can keep its small parts plain.
  const weight = (recipe) => { const base = expand(recipe); return base.solids.length + base.pos.length / 9 - base.draft; };

  globalThis.FranklinParts = { finish, place, weight, fill, area, steps: Object.keys(STEPS) };
})();
