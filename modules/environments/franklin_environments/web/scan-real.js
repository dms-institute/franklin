// SPDX-License-Identifier: Apache-2.0
// Reads the things out of a scan made with a phone. Such a scan is wavy, has holes, and runs neighboring things together, so
// touching points say little. Instead the home is looked at as columns seen from above: every piece that stands out by height or
// color is tried against the shape of each kind of thing, and the best set of pieces that do not overlap is kept.
(() => {
  "use strict";
  const { min, max, abs, floor, round, hypot, PI } = Math, G = .04, BIN = .05, BINS = 52;
  const clamp = (v, a = 0, b = 1) => min(b, max(a, v)), mid = (list, at = .5) => { const s = Float32Array.from(list).sort(); return s.length ? s[min(s.length - 1, floor(s.length * at))] : 0; };
  // 1 inside [b, c], falling to 0 at a and d.
  const fit = (v, [a, b, c, d]) => (v < a || v > d ? 0 : v < b ? .25 + .75 * (v - a) / (b - a || 1) : v > c ? .25 + .75 * (d - v) / (d - c || 1) : 1);

  // How far the floor of this scan is from a level one, 0 for a drawing.
  const roughness = (pos) => { let near = 0, off = 0; for (let i = 1; i < pos.length; i += 9) { const y = abs(pos[i]); if (y < .08) { near++; if (y > .018) off++; } } return near ? off / near : 1; };

  // The floor of a real scan waves by a few centimeters: its height is found patch by patch.
  const floorUnder = (pos, box, at = 0) => {
    const g = .3, w = Math.ceil((box.x1 - box.x0) / g), h = Math.ceil((box.z1 - box.z0) / g), tally = new Uint16Array(w * h * 30), out = new Float32Array(w * h).fill(NaN);
    for (let i = 0; i < pos.length; i += 3) { const y = pos[i + 1] - at; if (y < -.15 || y >= .15) continue; const u = floor((pos[i] - box.x0) / g), v = floor((pos[i + 2] - box.z0) / g); if (u >= 0 && v >= 0 && u < w && v < h) tally[(v * w + u) * 30 + floor((y + .15) / .01)]++; }
    for (let c = 0; c < w * h; c++) { let best = 0, at = -1, sum = 0; for (let b = 0; b < 30; b++) { const s = (tally[c * 30 + b - 1] || 0) + tally[c * 30 + b] + (tally[c * 30 + b + 1] || 0); sum += tally[c * 30 + b]; if (s > best * 1.15) { best = s; at = b; } } if (sum > 60 && best > sum * .35) out[c] = (at + .5) * .01 - .15; }
    for (let turn = 0; turn < 40 && out.some(Number.isNaN); turn++) { const was = out.slice(); for (let c = 0; c < w * h; c++) if (Number.isNaN(was[c])) { const u = c % w, v = (c - u) / w; let s = 0, k = 0; for (const [a, b] of [[u - 1, v], [u + 1, v], [u, v - 1], [u, v + 1]]) if (a >= 0 && b >= 0 && a < w && b < h && !Number.isNaN(was[b * w + a])) { s += was[b * w + a]; k++; } if (k) out[c] = s / k; } }
    return (x, z) => { const u = clamp((x - box.x0) / g - .5, 0, w - 1.001), v = clamp((z - box.z0) / g - .5, 0, h - 1.001), a = floor(u), b = floor(v), p = u - a, q = v - b, at = (i, j) => out[min(h - 1, j) * w + min(w - 1, i)] || 0; return (at(a, b) * (1 - p) + at(a + 1, b) * p) * (1 - q) + (at(a, b + 1) * (1 - p) + at(a + 1, b + 1) * p) * q; };
  };

  // Makes floor and ceiling level everywhere, and everything between them in proportion.
  const flatten = (pos, top, roofed) => {
    const xs = [], zs = []; for (let i = 0; i < pos.length; i += 51) { xs.push(pos[i]); zs.push(pos[i + 2]); } const box = { x0: mid(xs, .001) - .1, x1: mid(xs, .999) + .1, z0: mid(zs, .001) - .1, z1: mid(zs, .999) + .1 }; if (!(box.x1 - box.x0 < 120 && box.z1 - box.z0 < 120)) return;
    const under = floorUnder(pos, box), over = roofed ? floorUnder(pos, box, top) : () => 0; for (let i = 0; i < pos.length; i += 3) { const t = clamp(pos[i + 1] / top), x = pos[i], z = pos[i + 2]; pos[i + 1] -= under(x, z) * (1 - t) + over(x, z) * t; }
  };

  // Columns of the scan, 4 cm across: what is filled, how high, what color on top.
  const columns = (pos, col, box, top) => {
    const w = Math.ceil((box.x1 - box.x0) / G), h = Math.ceil((box.z1 - box.z0) / G), under = floorUnder(pos, box), n = pos.length / 3, full = new Uint16Array(w * h * BINS), low = new Float32Array(w * h), high = new Float32Array(w * h), cell = new Int32Array(n).fill(-1), ys = new Float32Array(n);
    for (let i = 0; i < n; i++) { const u = floor((pos[i * 3] - box.x0) / G), v = floor((pos[i * 3 + 2] - box.z0) / G); if (u < 0 || v < 0 || u >= w || v >= h) continue; const y = pos[i * 3 + 1] - under(pos[i * 3], pos[i * 3 + 2]), b = floor(y / BIN); ys[i] = y; if (b < 0 || b >= BINS || y > top - .12) continue; cell[i] = v * w + u; full[cell[i] * BINS + b]++; }
    // Walls are filled nearly from the middle to the ceiling.
    const wall = new Uint8Array(w * h), from = floor(1 / BIN), to = floor((top - .2) / BIN), upper = floor((top - .6) / BIN);
    for (let c = 0; c < w * h; c++) { let k = 0, l = 0; for (let b = from; b < to; b++) { const on = full[c * BINS + b] > 0; k += on; if (b >= upper) l += on; } if (k > (to - from) * .5 && l > (to - upper) * .6) wall[c] = 1; }
    // What stands on the floor, and what hangs over it, are two pictures.
    for (let c = 0; c < w * h; c++) { if (wall[c]) continue; let start = -1, last = -1, runs = []; for (let b = 1; b < min(BINS, to + 2); b++) if (full[c * BINS + b]) { if (start < 0) start = b; else if (b - last > 5) { runs.push([start, last]); start = b; } last = b; } if (start >= 0) runs.push([start, last]);
      const upperRun = runs.at(-1); if (!upperRun) continue; if (runs.length > 1 && upperRun[0] * BIN > 1.15) { high[c] = (upperRun[1] + 1) * BIN; const under = runs.filter((r) => r[0] * BIN <= 1.15).at(-1); if (under) low[c] = (under[1] + 1) * BIN; } else if (upperRun[0] * BIN > 1.15) high[c] = (upperRun[1] + 1) * BIN; else low[c] = (upperRun[1] + 1) * BIN; }
    // Finer heights, and the color, of the top of each.
    const make = (map) => { const y = new Float32Array(w * h), hue = new Float32Array(w * h * 4); for (let i = 0; i < n; i++) { const c = cell[i]; if (c < 0 || !map[c]) continue; if (ys[i] > map[c] - BIN - .02 && ys[i] <= map[c]) { y[c] = max(y[c], ys[i]); if (col) { for (let j = 0; j < 3; j++) hue[c * 4 + j] += col[i * 3 + j]; } hue[c * 4 + 3]++; } } for (let c = 0; c < w * h; c++) if (hue[c * 4 + 3]) for (let j = 0; j < 3; j++) hue[c * 4 + j] /= hue[c * 4 + 3]; return { y, hue }; };
    const m = { w, h, box, full, wall, cell, ys, low: make(low), high: make(high), top }; tidy(m); return m;
  };
  // A wall that waves leaves a rough edge beside it, and rugs and thresholds rise a little: neither is a thing.
  const tidy = (m) => {
    const { w, h, wall, low, high } = m, n = w * h, near = [-1, 1, -w, w, -w - 1, -w + 1, w - 1, w + 1]; for (let turn = 0; turn < 2; turn++) { const add = []; for (let c = 0; c < n; c++) if (!wall[c] && (low.y[c] > 1.25 || (high.y[c] > 1.6 && !low.y[c]))) { let k = 0; for (const o of near) k += wall[c + o] || 0; if (k >= 2) { let filled = 0; for (let b = 14; b < 30; b++) filled += m.full[c * BINS + b] > 0; if (filled > 5) add.push(c); } } for (const c of add) wall[c] = 1; }
    for (const layer of [low, high]) { const y = layer.y, on = new Uint8Array(n), core = new Uint8Array(n); for (let c = 0; c < n; c++) on[c] = y[c] > .13 && !wall[c] ? 1 : 0;
      for (let c = w + 1; c < n - w - 1; c++) { let k = on[c]; for (const o of near) k += on[c + o]; if (k >= 8) core[c] = 1; } for (let c = w + 1; c < n - w - 1; c++) if (on[c]) { let k = core[c]; for (const o of near) k += core[c + o]; if (!k) y[c] = 0; } else y[c] = 0; }
    // Only what can be walked up to from inside the rooms counts; the far side of the walls does not.
    m.inside = (starts) => { const seen = new Uint8Array(n), stack = []; for (let c = 0; c < n; c++) if (starts(c % w, floor(c / w)) && !wall[c]) { seen[c] = 1; stack.push(c); } while (stack.length) { const c = stack.pop(); for (const o of [-1, 1, -w, w]) { const q = c + o; if (q >= 0 && q < n && !seen[q] && !wall[q] && (low.y[q] || high.y[q] || m.full[q * BINS])) { seen[q] = 1; stack.push(q); } } } for (let c = 0; c < n; c++) if (!seen[c]) low.y[c] = high.y[c] = 0; };
  };

  // Every way of putting neighboring columns together, from the most alike to the least.
  const pieces = (m, layer, weigh, least = 14, most = 6000) => {
    const { w, h } = m, { y, hue } = layer, n = w * h, up = new Int32Array(n).map((_, i) => i), size = new Int32Array(n).fill(1), cells = new Array(n), edges = [];
    const find = (i) => { while (up[i] !== i) { up[i] = up[up[i]]; i = up[i]; } return i; }, on = (c) => y[c] > .13 && !m.wall[c];
    for (let c = 0; c < n; c++) { if (!on(c)) continue; cells[c] = [c]; const u = c % w, v = (c - u) / w; for (const [a, b, far] of [[1, 0, 0], [0, 1, 0], [1, 1, .004], [-1, 1, .004], [2, 0, .02], [0, 2, .02]]) { if (u + a < 0 || u + a >= w || v + b >= h) continue; const o = c + a + b * w; if (on(o)) edges.push([weigh(y, hue, c, o) + far, c, o]); } }
    edges.sort((a, b) => a[0] - b[0]); const out = [];
    for (const [, a, b] of edges) { let p = find(a), q = find(b); if (p === q) continue; if (size[p] < size[q]) [p, q] = [q, p]; if (size[q] >= least) { if (size[p] <= most) out.push(cells[p].slice()); if (size[q] <= most) out.push(cells[q].slice()); } up[q] = p; size[p] += size[q]; if (size[q] > 0) for (const c of cells[q]) cells[p].push(c); cells[q] = null; }
    for (let c = 0; c < n; c++) if (cells[c] && up[c] === c && size[c] >= least && size[c] <= most) out.push(cells[c]); return out;
  };
  const tint = (hue, a, b) => hypot(hue[a * 4] - hue[b * 4], hue[a * 4 + 1] - hue[b * 4 + 1], hue[a * 4 + 2] - hue[b * 4 + 2]) / 255;
  const WAYS = [(y, hue, a, b) => abs(y[a] - y[b]), (y, hue, a, b) => abs(y[a] - y[b]) + tint(hue, a, b) * .5, (y, hue, a, b) => (max(y[a], y[b]) < .62 ? .2 : 1) * abs(y[a] - y[b]) + tint(hue, a, b) * .15];

  const measure = (m, layer, cells, high) => {
    const { w, box, full } = m, { y, hue } = layer, us = Float32Array.from(cells, (c) => (c % w + .5) * G), vs = Float32Array.from(cells, (c) => (floor(c / w) + .5) * G), n = cells.length;
    const few = max(1, floor(n / 400)), around = (deg, step = few) => { const n = Math.ceil(us.length / step), c = Math.cos(deg * PI / 180), s = Math.sin(deg * PI / 180), a = new Float32Array(n), b = new Float32Array(n); for (let i = 0; i < n; i++) { const o = i * step; a[i] = us[o] * c + vs[o] * s; b[i] = -us[o] * s + vs[o] * c; } const p = a.slice().sort(), q = b.slice().sort(), k = floor(n * .015), u0 = p[k] - G / 2, u1 = p[n - 1 - k] + G / 2, v0 = q[k] - G / 2, v1 = q[n - 1 - k] + G / 2; return { deg, c, s, a, b, u0, u1, v0, v1, area: (u1 - u0) * (v1 - v0) }; };
    const straight = around(0); let best = straight; for (let d = 6; d < 90; d += 6) { const f = around(d); if (f.area < best.area) best = f; } const f = around(best.area < straight.area * .84 ? best.deg : 0, 1), W = f.u1 - f.u0, D = f.v1 - f.v0, cu = (f.u0 + f.u1) / 2, cv = (f.v0 + f.v1) / 2;
    const tops = Float32Array.from(cells, (c) => y[c]).sort(), at = (t) => tops[min(n - 1, floor(n * t))], step = .01, tally = new Uint16Array(300); for (const t of tops) tally[min(299, floor(t / step))]++; let level = 0, share = 0; for (let i = 3; i < 296; i++) { let s = 0; for (let j = -3; j <= 3; j++) s += tally[i + j]; if (s > share) { share = s; level = (i + .5) * step; } }
    // How much of its edge is a real edge: a drop to the floor, a wall, or another height.
    const own = (m.own ||= new Int32Array(m.w * m.h + 4 * m.w)), id = (m.turn = (m.turn || 0) + 1); for (const c of cells) own[c] = id; let rim = 0, real = 0, walled = 0, open = 0; for (const c of cells) for (const o of [1, -1, w, -w]) { if (own[c + o] === id || own[c + 2 * o] === id) continue; rim++; const wall = m.wall[c + o] || m.wall[c + 2 * o] || m.wall[c + 3 * o]; if (wall) { walled++; real++; continue; } const t = max(y[c + o] || 0, 0); if (t < .08) { open++; real++; } else if (abs(t - y[c]) > .07) real += min(1, abs(t - y[c]) / .16); else if (hue[(c + o) * 4 + 3] && tint(hue, c, c + o) > .16) real += .5; }
    // Sides filled from near the floor to the top: a cupboard has them, a table has not.
    const H = at(.9), sides = [0, 0, 0, 0], rows = max(1, floor(H * .8 / BIN) - 2), slots = [D, D, W, W].map((v) => max(1, round(v / G))), seen = slots.map((k) => new Uint32Array(k * rows)), deep = .1; const reach = Math.ceil((hypot(W, D) / 2 + .1) / G), x = cu * f.c - cv * f.s, z = cu * f.s + cv * f.c, ux = floor(x / G), vz = floor(z / G);
    let filled = 0, stand = 0; for (const c of cells) { let k = 0; for (let b = 2; b < 2 + rows; b++) if (full[c * BINS + b]) k++; if (k > rows * .5) stand++; if (k) filled++; }
    for (const c of cells) { const i = c % w, j = (c - i) / w, a = ((i + .5) * G * f.c + (j + .5) * G * f.s - f.u0) / W, b = (-(i + .5) * G * f.s + (j + .5) * G * f.c - f.v0) / D; for (const [s, t, k, l] of [[0, a, b, W], [1, 1 - a, b, W], [2, b, a, D], [3, 1 - b, a, D]]) if (t * l < deep) { const e = clamp(floor(k * slots[s]), 0, slots[s] - 1); for (let r = 0; r < rows; r++) if (full[c * BINS + 2 + r]) seen[s][e * rows + r]++; } }
    for (let s = 0; s < 4; s++) { let k = 0; for (const v of seen[s]) if (v) k++; sides[s] = k / seen[s].length; }
    // The high side is its back.
    const highs = [0, 0, 0, 0], of = [0, 0, 0, 0], cut = at(.5) + .1; for (let i = 0; i < n; i++) { const a = (f.a[i] - f.u0) / W, b = (f.b[i] - f.v0) / D; for (const [s, t] of [[0, b], [1, 1 - b], [2, a], [3, 1 - a]]) if (t < .3) { of[s]++; if (y[cells[i]] > cut) highs[s]++; } }
    const middle = []; for (let i = 0; i < n; i++) { const a = (f.a[i] - f.u0) / W, b = (f.b[i] - f.v0) / D; if (a > .25 && a < .75 && b > .25 && b < .75) middle.push(y[cells[i]]); }
    let dark = 0, light = 0, green = 0, tone = [0, 0, 0], k = 0; for (const c of cells) { if (!hue[c * 4 + 3]) continue; const [r, g, b] = [hue[c * 4], hue[c * 4 + 1], hue[c * 4 + 2]], v = (r * 2 + g * 3 + b) / 6; k++; tone = [tone[0] + r, tone[1] + g, tone[2] + b]; if (v < 60) dark++; if (v > 135 && max(r, g, b) - min(r, g, b) < 50) light++; if (g > r * 1.08 && g > b * 1.08) green++; }
    k ||= 1; return { cells, deg: f.deg, x: box.x0 + x, z: box.z0 + z, W, D, long: max(W, D), short: min(W, D), fill: min(1, n * G * G / (W * D)), area: n * G * G, h10: at(.1), h50: at(.5), h90: at(.9), top: at(.97), level, flat: share / n, core: mid(middle.length ? middle : [at(.5)]), rim: rim ? real / rim : 0, walled: walled / (rim || 1), open: open / (rim || 1), solid: max(...sides), sides, stand: stand / n, legs: filled / n, highs: highs.map((v, i) => (of[i] ? v / of[i] : 0)), dark: dark / k, light: light / k, green: green / k, tone: tone.map((v) => round(v / k)), high };
  };

  // Each kind: long side, short side, height; then what else must hold.
  const back = (t) => max(...t.highs), KINDS = {
    bed: (t) => fit(t.long, [1.5, 1.85, 2.25, 2.6]) * fit(t.short, [.75, .88, 2, 2.2]) * fit(t.h50, [.28, .4, .75, .95]) * clamp(t.fill / .72) * (t.long * t.short > 2.6 ? 1.15 : .8),
    sofa: (t) => fit(t.long, [1.15, 1.4, 2.7, 3.4]) * fit(t.short, [.62, .75, 1.15, 2.3]) * fit(t.core, [.28, .36, .6, .75]) * fit(t.h90, [.5, .62, 1, 1.2]) * (back(t) > .35 ? 1.12 : .6) * clamp(t.fill / .55) * (t.flat > .8 ? .6 : 1),
    armchair: (t) => fit(t.long, [.6, .7, 1.05, 1.2]) * fit(t.short, [.55, .64, 1, 1.1]) * fit(t.core, [.28, .35, .58, .7]) * fit(t.h90, [.52, .64, 1.1, 1.25]) * (back(t) > .35 ? 1.1 : .55) * clamp(t.fill / .7) * (t.flat > .8 ? .5 : 1),
    chair: (t) => fit(t.long, [.34, .42, .66, .78]) * fit(t.short, [.28, .36, .6, .68]) * fit(t.top, [.62, .74, 1.12, 1.3]) * fit(t.core, [.3, .38, .62, .95]) * (back(t) > .25 && t.h50 < t.top - .15 ? 1.1 : .5) * clamp(t.fill / .6),
    stool: (t) => fit(t.long, [.24, .3, .62, .85]) * fit(t.short, [.22, .28, .55, .7]) * fit(t.h50, [.24, .34, .6, .85]) * clamp(t.flat / .6) * clamp(t.fill / .7) * .85 * (t.open > .5 ? 1 : .6),
    "dining table": (t) => fit(t.long, [.7, .85, 2.2, 2.8]) * fit(t.short, [.55, .68, 1.15, 1.4]) * fit(t.level, [.62, .69, .82, .92]) * clamp(t.flat / .5) * clamp(t.fill / .65) * (t.walled > .35 ? .75 : 1.05) * (1.15 - .5 * t.solid),
    desk: (t) => fit(t.long, [.75, .95, 1.8, 2.4]) * fit(t.short, [.38, .48, .85, 1]) * fit(t.level, [.62, .68, .82, .92]) * clamp(t.flat / .4) * clamp(t.fill / .65) * (t.walled > .15 ? 1.05 : .7) * (1.15 - .5 * t.solid),
    "coffee table": (t) => fit(t.long, [.5, .65, 1.4, 1.8]) * fit(t.short, [.38, .45, .95, 1.2]) * fit(t.level, [.22, .3, .52, .6]) * clamp(t.flat / .5) * clamp(t.fill / .7) * (t.walled > .2 ? .6 : 1),
    "side table": (t) => fit(t.long, [.28, .34, .62, .8]) * fit(t.short, [.24, .3, .55, .65]) * fit(t.level, [.4, .47, .72, .8]) * clamp(t.flat / .55) * clamp(t.fill / .75) * .88,
    nightstand: (t) => fit(t.long, [.28, .36, .6, .72]) * fit(t.short, [.24, .3, .5, .6]) * fit(t.level, [.35, .42, .68, .78]) * clamp(t.flat / .5) * clamp(t.fill / .75) * (t.walled > .1 ? .9 : .6) * (.6 + .5 * t.solid),
    cabinet: (t) => fit(t.long, [.4, .55, 2.4, 3.2]) * fit(t.short, [.2, .28, .62, .75]) * fit(t.h50, [.4, .6, 1.5, 1.8]) * clamp(t.fill / .72) * (t.walled > .15 ? 1.08 : .7) * (.55 + .6 * t.solid) * (t.flat > .35 ? 1 : .8),
    "tv stand": (t) => fit(t.long, [.8, 1, 2.3, 2.8]) * fit(t.short, [.26, .32, .55, .65]) * fit(t.level, [.25, .34, .62, .7]) * clamp(t.fill / .72) * (t.walled > .15 ? 1.05 : .75) * clamp(t.flat / .4) * (.65 + .5 * t.solid),
    dresser: (t) => fit(t.long, [.65, .8, 1.7, 2]) * fit(t.short, [.34, .4, .58, .66]) * fit(t.level, [.65, .75, 1.2, 1.35]) * clamp(t.fill / .75) * (t.walled > .15 ? 1.05 : .75) * clamp(t.flat / .45) * (.5 + .6 * t.solid) * .97,
    counter: (t) => fit(t.long, [.9, 1.3, 4.5, 6]) * fit(t.short, [.45, .54, .75, 2]) * fit(t.level, [.78, .84, .97, 1.05]) * clamp(t.fill / .55) * (t.walled > .15 ? 1.12 : .85) * clamp(t.flat / .4) * (.55 + .6 * t.solid) * 1.02,
    wardrobe: (t) => fit(t.long, [.55, .75, 2.6, 3.4]) * fit(t.short, [.35, .45, .72, .85]) * fit(t.h50, [1.5, 1.75, 2.45, 2.6]) * clamp(t.fill / .65) * (t.walled > .12 ? 1.05 : .65) * (.5 + .6 * t.solid),
    bookcase: (t) => fit(t.long, [.4, .55, 1.8, 2.6]) * fit(t.short, [.16, .22, .42, .5]) * fit(t.h50, [1.05, 1.35, 2.3, 2.55]) * clamp(t.fill / .65) * (t.walled > .15 ? 1.08 : .6) * (.6 + .5 * t.solid),
    fridge: (t) => fit(t.long, [.5, .56, .95, 1.1]) * fit(t.short, [.48, .54, .8, .9]) * fit(t.h50, [1.25, 1.45, 1.95, 2.1]) * clamp(t.fill / .75) * (.55 + .6 * t.solid) * 1.05,
    washer: (t) => fit(t.long, [.5, .56, .72, .8]) * fit(t.short, [.45, .52, .68, .75]) * fit(t.level, [.78, .82, .95, 1.1]) * clamp(t.fill / .8) * (.45 + .6 * t.solid) * (.75 + .3 * t.light),
    toilet: (t) => fit(t.long, [.42, .52, .82, .9]) * fit(t.short, [.32, .36, .52, .6]) * fit(t.core, [.33, .37, .5, .58]) * fit(t.top, [.36, .6, 1, 1.2]) * (back(t) > .3 ? 1.15 : .8) * (.45 + .75 * t.light),
    bath: (t) => fit(t.long, [1.3, 1.45, 1.85, 2]) * fit(t.short, [.6, .66, .9, 1]) * fit(t.h90, [.42, .48, .68, .78]) * (t.core < t.h90 - .1 ? 1.25 : .4) * (.5 + .7 * t.light),
    plant: (t) => fit(t.long, [.25, .35, 1.1, 1.5]) * fit(t.short, [.25, .3, 1, 1.3]) * fit(t.top, [.4, .6, 2, 2.4]) * (t.green > .5 && t.flat < .35 ? .9 : 0),
    bin: (t) => fit(t.long, [.18, .22, .42, .5]) * fit(t.short, [.16, .2, .38, .45]) * fit(t.h90, [.24, .3, .7, .8]) * clamp(t.fill / .75) * (t.open > .4 ? .72 : .5),
    box: (t) => fit(t.long, [.2, .28, .75, .95]) * fit(t.short, [.16, .22, .6, .75]) * fit(t.h50, [.1, .15, .5, .6]) * clamp(t.fill / .7) * .55,
  }, OVER = {
    "wall cabinet": (t) => fit(t.long, [.35, .5, 4, 6]) * fit(t.short, [.2, .26, .45, .6]) * fit(t.h50, [1.6, 1.85, 2.5, 2.6]) * clamp(t.fill / .65) * (t.walled > .15 ? 1.1 : .5),
    shelf: (t) => fit(t.long, [.3, .45, 1.8, 2.6]) * fit(t.short, [.1, .14, .34, .45]) * fit(t.h50, [1.15, 1.25, 2, 2.3]) * clamp(t.fill / .6) * (t.walled > .15 ? .85 : .4),
  };

  // Screens: thin upright panels, dark all over. They are looked for by themselves, as they stand on, or hang over, other things.
  const screens = (m, pos, col) => {
    if (!col) return []; const { w, h, box } = m, n = w * h, dark = new Uint32Array(n), any = new Uint32Array(n), out = []; for (let i = 0; i < m.cell.length; i++) { const c = floor((pos[i * 3 + 2] - box.z0) / G) * w + floor((pos[i * 3] - box.x0) / G), y = m.ys[i]; if (m.cell[i] < 0 || y < .4 || y > 2) continue; const b = 1 << floor((y - .4) / BIN), v = (col[i * 3] * 2 + col[i * 3 + 1] * 3 + col[i * 3 + 2]) / 6; any[c] |= b; if (v < 62) dark[c] |= b; }
    const bits = (v) => { let k = 0; while (v) { v &= v - 1; k++; } return k; }, longest = (v) => { let best = 0, from = 0, start = 0, gap = 0, run = 0; for (let b = 0; b < 32; b++) { if (v >>> b & 1) { if (!run) start = b; run = b - start + 1; gap = 0; if (run > best) { best = run; from = start; } } else if (run && ++gap > 1) run = 0; } return [best, from]; };
    const run = new Uint8Array(n), foot = new Uint8Array(n); for (let c = 0; c < n; c++) if (dark[c]) { const [k, f] = longest(dark[c]); if (k >= 6 && k <= 22) { run[c] = k; foot[c] = f; } }
    const seen = new Uint8Array(n); for (let s = 0; s < n; s++) { if (!run[s] || seen[s]) continue; const cells = [], stack = [s]; seen[s] = 1; while (stack.length) { const c = stack.pop(); cells.push(c); for (let b = -2; b <= 2; b++) for (let a = -2; a <= 2; a++) { const o = c + a + b * w; if (o >= 0 && o < n && run[o] && !seen[o] && abs(run[o] - run[c]) < 6 && abs(foot[o] - foot[c]) < 6) { seen[o] = 1; stack.push(o); } } } if (cells.length < 9) continue;
      let mx = 0, mz = 0; for (const c of cells) { mx += c % w; mz += floor(c / w); } mx /= cells.length; mz /= cells.length; let a = 0, b = 0, d = 0; for (const c of cells) { const x = c % w - mx, z = floor(c / w) - mz; a += x * x; b += x * z; d += z * z; } const turn = .5 * Math.atan2(2 * b, a - d), C = Math.cos(turn), S = Math.sin(turn), us = cells.map((c) => (c % w - mx) * C + (floor(c / w) - mz) * S), vs = cells.map((c) => -(c % w - mx) * S + (floor(c / w) - mz) * C), long = (mid(us, .98) - mid(us, .02) + 1) * G, short = (mid(vs, .95) - mid(vs, .05) + 1) * G, y0 = mid(cells.map((c) => foot[c])) * BIN + .4, high = mid(cells.map((c) => run[c])) * BIN;
      const s2 = fit(long, [.45, .65, 1.5, 1.8]) * fit(short, [0, .03, .14, .26]) * fit(high, [.26, .36, .85, 1.1]) * fit(long / high, [1, 1.35, 2, 2.8]) * fit(y0, [.38, .45, 1.4, 1.6]); if (s2 < .3) continue; let deg = turn * 180 / PI; if (deg < 0) deg += 180; const swap = deg >= 90; if (swap) deg -= 90; deg = deg < 6 || deg > 84 ? (deg > 84 ? 90 : 0) : deg; const across = swap !== (deg === 90); if (deg === 90) deg = 0; const [W, D] = across ? [short, long] : [long, short];
      out.push({ kind: "television", s: s2, all: [{ kind: "television", s: s2 }, { kind: "picture", s: s2 * .4 }], high: false, screen: true, t: { cells, deg, x: box.x0 + (mx + .5) * G, z: box.z0 + (mz + .5) * G, W, D, y0, top: y0 + high, h90: y0 + high, highs: [0, 0, 0, 0], tone: [30, 30, 32], area: long * short } }); }
    return out;
  };
  // Basins and hobs are let into the worktop: a basin is a dip in it, a hob a dark square on it.
  const letIn = (m, worktops) => {
    const { w, box } = m, { y, hue } = m.low, out = []; for (const c of worktops) { const own = new Set(c.t.cells); let u0 = 1e9, u1 = 0, v0 = 1e9, v1 = 0; for (const e of own) { const u = e % w, v = floor(e / w); u0 = min(u0, u); u1 = max(u1, u); v0 = min(v0, v); v1 = max(v1, v); } const level = c.t.level, a = c.t.deg * PI / 180, inside = (e) => { const x = box.x0 + (e % w + .5) * G - c.t.x, z = box.z0 + (floor(e / w) + .5) * G - c.t.z; return abs(x * Math.cos(a) + z * Math.sin(a)) < c.t.W / 2 - .02 && abs(-x * Math.sin(a) + z * Math.cos(a)) < c.t.D / 2 - .02; };
      const look = (test, kind, long, short, others) => { const seen = new Set(); for (let v = v0; v <= v1; v++) for (let u = u0; u <= u1; u++) { const s = v * w + u; if (seen.has(s) || !inside(s) || !test(s)) continue; const cells = [], stack = [s]; seen.add(s); while (stack.length) { const e = stack.pop(); cells.push(e); for (const o of [e - 1, e + 1, e - w, e + w]) if (!seen.has(o) && inside(o) && test(o)) { seen.add(o); stack.push(o); } } if (cells.length < 40) continue; const us = cells.map((e) => e % w), vs = cells.map((e) => floor(e / w)), W = (mid(us, .97) - mid(us, .03) + 1) * G, D = (mid(vs, .97) - mid(vs, .03) + 1) * G, fill = cells.length * G * G / (W * D), sc = fit(max(W, D), long) * fit(min(W, D), short) * clamp(fill / .7) * .85; if (sc > .4) out.push({ kind, s: sc, all: [{ kind, s: sc }, ...others.map((o) => ({ kind: o, s: sc * .4 }))], high: false, on: level, t: { cells, deg: 0, x: box.x0 + (mid(us) + .5) * G, z: box.z0 + (mid(vs) + .5) * G, W, D, y0: kind === "sink" ? level - .18 : level - .02, top: level + .02, h90: level + .02, highs: [0, 0, 0, 0], tone: null, area: W * D } }); } };
      look((e) => y[e] > level - .32 && y[e] < level - .06, "sink", [.28, .36, .85, 1.1], [.22, .28, .5, .58], ["stove"]);
      look((e) => hue[e * 4 + 3] && abs(y[e] - level) < .08 && (hue[e * 4] * 2 + hue[e * 4 + 1] * 3 + hue[e * 4 + 2]) / 6 < 55, "stove", [.45, .52, .85, 1], [.38, .44, .62, .7], ["sink"]); }
    return out;
  };

  const things = ({ pos, col, box, top, near, room, say = () => {} }) => {
    const m = columns(pos, col, box, top), tried = []; m.inside((u, v) => room(box.x0 + (u + .5) * G, box.z0 + (v + .5) * G));
    for (const [layer, high] of [[m.low, false], [m.high, true]]) { const seen = new Set(); for (const way of WAYS) for (const cells of pieces(m, layer, way, 20, 5500)) { let a = 0, b = 0; for (const c of cells) { a += c; b ^= Math.imul(c, 0x9E3779B1); } const key = cells.length + ":" + a + ":" + b; if (seen.has(key)) continue; seen.add(key); const u = mid(cells.map((c) => c % m.w)), v = mid(cells.map((c) => floor(c / m.w))); if (!near(box.x0 + u * G, box.z0 + v * G)) continue; const t = measure(m, layer, cells, high), list = Object.entries(high && t.stand < .06 ? OVER : KINDS).map(([kind, f]) => ({ kind, s: f(t) * (.3 + .75 * t.rim) })).sort((p, q) => q.s - p.s); if (list[0].s > .2) tried.push({ t, high, kind: list[0].kind, s: list[0].s, all: list.slice(0, 6).filter((o) => o.s > list[0].s * .3) }); } }
    // The most convincing first; whatever overlaps it is another reading of the same thing.
    for (const c of tried) c.rank = c.s * c.t.area ** .22; tried.sort((a, b) => b.rank - a.rank); const taken = [new Uint8Array(m.w * m.h), new Uint8Array(m.w * m.h)], kept = [];
    for (const c of tried) { const map = taken[c.high ? 1 : 0]; let k = 0; for (const e of c.t.cells) k += map[e]; if (k > c.t.cells.length * .2) continue; for (const e of c.t.cells) map[e] = 1; kept.push(c); }
    for (let i = kept.length - 1; i >= 0; i--) { const c = kept[i], own = new Set(c.t.cells), worth = (o) => o.s ** 1.5 * o.t.cells.length, parts = [], used = new Set(); for (const o of tried) { if (o === c || o.high !== c.high || o.s < .45 || o.t.cells.length > c.t.cells.length * .92) continue; let k = 0, l = 0; for (const e of o.t.cells) { if (own.has(e)) k++; if (used.has(e)) l++; } if (k < o.t.cells.length * .85 || l > o.t.cells.length * .15) continue; for (const e of o.t.cells) used.add(e); parts.push(o); } if (parts.reduce((a, o) => a + worth(o), 0) > worth(c) * 1.02) kept.splice(i, 1, ...parts); }
    for (const c of [...screens(m, pos, col), ...letIn(m, kept.filter((c) => !c.high && ["counter", "cabinet", "dresser", "washer", "desk"].includes(c.kind) && c.t.level > .7 && c.t.level < 1.08))]) if (near(c.t.x, c.t.z)) kept.push(c);
    say({ m, tried, kept }); return kept;
  };
  globalThis.scanReal = { roughness, flatten, things, G };
})();
