// SPDX-License-Identifier: Apache-2.0
// Reads the room file Apple's room scanner (RoomPlan) makes on an iPhone or iPad with LiDAR. In it the walls, doors, windows, and
// furniture are already named and measured, so nothing has to be guessed from points.
(() => {
  "use strict";
  const { min, max, abs, floor, ceil, round, hypot, PI } = Math, SURE = { high: .95, medium: .75, low: .5 };
  const list = (v) => (Array.isArray(v) ? v : []), num = (v) => typeof v === "number" && Number.isFinite(v), first = (v) => (typeof v === "string" ? v : v && typeof v === "object" ? Object.keys(v)[0] : "") || "";
  const vector = (v, n) => { const a = Array.isArray(v) ? v.flat() : v && typeof v === "object" ? [v.x, v.y, v.z] : []; return a.length >= n && a.slice(0, n).every(num) ? a.slice(0, n) : null; };

  // A whole home holds its rooms' lists together, or one file for each room.
  const gather = (file) => { const rooms = Array.isArray(file) ? file : !list(file?.walls).length && Array.isArray(file?.rooms) ? file.rooms : [file], all = (key) => rooms.flatMap((r) => list(r?.[key])); return { walls: all("walls"), doors: all("doors"), windows: all("windows"), openings: all("openings"), floors: all("floors"), objects: all("objects"), sections: all("sections") }; };
  const isRoom = (file) => { const { walls } = gather(file); return walls.length > 0 && walls.some((w) => vector(w?.transform, 16) && vector(w?.dimensions, 3)); };

  const KIND = { refrigerator: "fridge", stove: "stove", bed: "bed", sink: "sink", washerDryer: "washer", toilet: "toilet", bathtub: "bath", television: "television" };
  const named = (sort, t) => {
    const long = max(t.w, t.d), deep = min(t.w, t.d); if (KIND[sort]) return [KIND[sort]];
    if (sort === "storage") return t.y > 1.05 ? [t.h < .12 ? "shelf" : "wall cabinet", "shelf"] : t.h > 1.5 ? (deep < .43 ? ["bookcase", "wardrobe"] : ["wardrobe", "bookcase", "cabinet"]) : t.h > .82 && t.h < 1 && deep > .52 ? ["counter", "cabinet", "dresser"] : ["cabinet", "dresser", "tv stand", "bookcase", "nightstand"];
    if (sort === "table") return t.h < .58 ? (long < .62 ? ["side table", "coffee table", "nightstand"] : ["coffee table", "side table"]) : long < .62 ? ["side table", "nightstand"] : deep < .72 ? ["desk", "dining table"] : ["dining table", "desk"];
    if (sort === "sofa") return long < 1.15 ? ["armchair", "sofa"] : ["sofa", "armchair"]; if (sort === "chair") return t.h < .62 ? ["stool", "chair"] : long > .82 ? ["armchair", "chair"] : ["chair", "office chair", "armchair", "stool"];
    if (sort === "oven") return t.y > .5 ? ["microwave", "stove"] : ["stove", "cabinet"]; return ["object", "cabinet"];
  };
  const SORTS = { livingRoom: "living", bedroom: "bed", bathroom: "bath", kitchen: "kitchen", diningRoom: "dining" };

  // Everything square to the plan, with the floor at 0, and a plain drawing of it in points to find the rooms from.
  const read = (file) => {
    const all = gather(file), notes = []; const place = (o) => { const m = vector(o?.transform, 16), s = vector(o?.dimensions, 3); if (!m || !s || s.some((v) => v < 0 || v > 100) || hypot(m[12], m[13], m[14]) > 1e3) return null; return { m, s, at: [m[12], m[13], m[14]], sure: SURE[first(o.confidence)] || .7, story: num(o.story) ? o.story : 0, sort: first(o.category), open: o.category?.door?.isOpen, corners: list(o.polygonCorners).map((c) => vector(c, 3)).filter(Boolean) }; };
    let walls = all.walls.map(place).filter((w) => w && w.s[0] > .05 && w.s[1] > .3); if (!walls.length) throw new Error("There are no walls in this room file.");
    const tally = new Map(); for (const w of walls) tally.set(w.story, (tally.get(w.story) || 0) + 1); const story = [...tally].sort((a, b) => b[1] - a[1])[0][0], here = (o) => o && o.story === story; if (tally.size > 1) notes.push("This file covers more than one floor. Franklin read the one with the most walls."); walls = walls.filter(here);
    let c4 = 0, s4 = 0; for (const w of walls) { const a = Math.atan2(w.m[2], w.m[0]) * 4; c4 += Math.cos(a) * w.s[0]; s4 += Math.sin(a) * w.s[0]; } const turn = -Math.atan2(s4, c4) / 4, C = Math.cos(turn), S = Math.sin(turn), spin = (x, z) => [x * C - z * S, x * S + z * C];
    const lows = walls.map((w) => w.at[1] - w.s[1] / 2).sort((a, b) => a - b), ground = lows[lows.length >> 1], heights = walls.map((w) => w.s[1]).sort((a, b) => a - b), top = max(1.8, min(6, heights[floor(heights.length * .6)]));
    const flat = (o) => { const [x, z] = spin(o.at[0], o.at[2]), [ax, az] = spin(o.m[0], o.m[2]), [fx, fz] = spin(o.m[8], o.m[10]); return { ...o, x, z, ax, az, fx, fz, y0: o.at[1] - o.s[1] / 2 - ground }; };
    const lines = walls.map(flat), tilted = lines.some((w) => min(abs(w.ax), abs(w.az)) > .17 && w.s[0] > .5); if (tilted) notes.push("Some walls stand at an angle. Franklin draws rooms as rectangles, so check those.");
    // The floor: what the walls close in, and the outline of the floor where the file has one.
    const G = .05, ends = lines.flatMap((w) => [-1, 1].map((k) => [w.x + k * w.ax * w.s[0] / 2, w.z + k * w.az * w.s[0] / 2])), x0 = min(...ends.map((e) => e[0])) - .5, z0 = min(...ends.map((e) => e[1])) - .5, W = ceil((max(...ends.map((e) => e[0])) + .5 - x0) / G), H = ceil((max(...ends.map((e) => e[1])) + .5 - z0) / G); if (W * H > 4e6) throw new Error("This scan is too large to be one floor of a home.");
    const wall = new Uint8Array(W * H), out = new Uint8Array(W * H), pos = [], cell = (x, z) => floor((z - z0) / G) * W + floor((x - x0) / G);
    for (const w of lines) { const n = ceil(w.s[0] / .02), high = w.s[1] > top * .7; for (let i = 0; i <= n; i++) { const t = (i / n - .5) * w.s[0], x = w.x + t * w.ax, z = w.z + t * w.az; for (const e of [0, 1]) wall[cell(x + e * .03, z + e * .03)] = 1; if (high) for (let y = .02; y < top; y += .025) pos.push(x, y, z); } }
    const stack = [0]; out[0] = 1; while (stack.length) { const c = stack.pop(), u = c % W; for (const o of [u && c - 1, u < W - 1 && c + 1, c - W, c + W]) if (o !== false && o >= 0 && o < W * H && !out[o] && !wall[o]) { out[o] = 1; stack.push(o); } }
    for (const f of all.floors.map(place).filter(here)) { const at = (f.corners.length > 2 ? f.corners : [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([a, b]) => [a * f.s[0] / 2, b * f.s[1] / 2, 0])).map(([a, b, c]) => spin(f.m[0] * a + f.m[4] * b + f.m[8] * c + f.m[12], f.m[2] * a + f.m[6] * b + f.m[10] * c + f.m[14]));
      for (let c = 0; c < W * H; c++) { if (!out[c]) continue; const x = x0 + (c % W + .5) * G, z = z0 + (floor(c / W) + .5) * G; let k = false; for (let i = 0, j = at.length - 1; i < at.length; j = i++) if ((at[i][1] > z) !== (at[j][1] > z) && x < (at[j][0] - at[i][0]) * (z - at[i][1]) / (at[j][1] - at[i][1]) + at[i][0]) k = !k; if (k) out[c] = 0; } }
    for (let c = 0; c < W * H; c++) if (!out[c]) for (const a of [.013, .037]) for (const b of [.013, .037]) { const x = x0 + (c % W) * G + a, z = z0 + floor(c / W) * G + b; pos.push(x, 0, z, x, top, z); }
    const openings = [["door", all.doors], ["window", all.windows], ["opening", all.openings]].flatMap(([sort, some]) => some.map(place).filter(here).map(flat).map((o) => ({ sort, open: o.open, sure: o.sure, axis: abs(o.ax) > abs(o.az) ? "z" : "x", x: o.x, z: o.z, wide: o.s[0], y0: max(0, o.y0), y1: min(top, o.y0 + o.s[1]) }))).filter((o) => o.wide > .2 && o.y1 > o.y0 + .2);
    let left = 0; const things = all.objects.map(place).filter(here).map(flat).flatMap((o) => { if (o.sort === "stairs") { left++; return []; } const t = { w: max(.02, o.s[0]), h: max(.02, o.s[1]), d: max(.02, o.s[2]), y: o.y0 < .28 && o.sort !== "television" ? 0 : max(0, o.y0) }, [kind, ...others] = named(o.sort, t); return [{ kind, others, sure: ["object"].includes(kind) || o.sort === "dishwasher" ? .5 : o.sure, x: o.x, z: o.z, ...t, turn: Math.atan2(o.fx, o.fz), hung: t.y > .28 }]; });
    if (left) notes.push("Stairs are in this file and are not drawn yet.");
    const sections = all.sections.filter((s) => !num(s?.story) || s.story === story).map((s) => ({ sort: SORTS[first(s?.label)], at: vector(s?.center, 3) })).filter((s) => s.sort && s.at).map((s) => ({ sort: s.sort, at: spin(s.at[0], s.at[2]) }));
    return { top, notes, turned: turn * 180 / PI, pos: Float32Array.from(pos), openings, things, sections };
  };
  globalThis.scanRooms = { isRoom, read };
})();
