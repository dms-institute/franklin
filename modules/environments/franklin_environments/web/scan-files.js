// SPDX-License-Identifier: Apache-2.0
// Reads the 3D files phone scanning apps save: GLB, OBJ, PLY, XYZ, LAS, the room file of Apple's scanner, or a zip of one of them. Nothing leaves this device.
// The answer is a cloud of colored points: { pos: Float32Array of x,y,z, col: Uint8Array of r,g,b or null, up: "x", "y", "z" or null when the file does not say }.
(() => {
  "use strict";
  const text = (bytes) => new TextDecoder().decode(bytes), MOST = 3e6, SPACING = .015;
  const fail = (words) => { throw new Error(words); };
  const NUMBERS = { char: [1, "getInt8"], int8: [1, "getInt8"], uchar: [1, "getUint8"], uint8: [1, "getUint8"], short: [2, "getInt16"], int16: [2, "getInt16"], ushort: [2, "getUint16"], uint16: [2, "getUint16"], int: [4, "getInt32"], int32: [4, "getInt32"], uint: [4, "getUint32"], uint32: [4, "getUint32"], float: [4, "getFloat32"], float32: [4, "getFloat32"], double: [8, "getFloat64"], float64: [8, "getFloat64"] };

  // Lines of numbers, read without making a string for each one.
  function* lines(bytes, from = 0) { for (let i = from; i < bytes.length;) { let e = bytes.indexOf(10, i); if (e < 0) e = bytes.length; if (e > i) yield [i, e]; i = e + 1; } }
  const words = (bytes, a, b) => { let s = ""; for (let i = a; i < b; i++) s += String.fromCharCode(bytes[i]); return s.trim().split(/[\s,;]+/); };

  // Meshes become points spread evenly over their faces.
  const spread = (meshes, up) => {
    let area = 0; const sized = meshes.map((m) => { const sizes = new Float32Array(m.tri.length / 3); for (let i = 0; i < sizes.length; i++) { const [a, b, c] = [m.tri[i * 3] * 3, m.tri[i * 3 + 1] * 3, m.tri[i * 3 + 2] * 3], p = m.pos, ux = p[b] - p[a], uy = p[b + 1] - p[a + 1], uz = p[b + 2] - p[a + 2], vx = p[c] - p[a], vy = p[c + 1] - p[a + 1], vz = p[c + 2] - p[a + 2]; const s = Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) / 2; if (Number.isFinite(s)) { sizes[i] = s; area += s; } } return sizes; });
    if (!area) fail("This file has no surfaces in it.");
    // The size of the units is not known yet, so the count is set by the area: about 1.5 cm apart in a home of ordinary size.
    let low = [1e30, 1e30, 1e30], high = [-1e30, -1e30, -1e30]; for (const m of meshes) for (let i = 0; i < m.pos.length; i++) { const k = i % 3, v = m.pos[i]; if (v < low[k]) low[k] = v; if (v > high[k]) high[k] = v; }
    const longest = Math.max(high[0] - low[0], high[1] - low[1], high[2] - low[2]), guess = longest > 3000 ? .001 : longest > 300 ? .01 : 1, n = Math.min(MOST, Math.max(2e5, Math.round((area * guess * guess) / (SPACING * SPACING)))), step = area / n;
    const pos = new Float32Array((n + 8) * 3), colored = meshes.some((m) => m.col || m.paint || m.tone), col = colored ? new Uint8Array((n + 8) * 3).fill(200) : null; let at = 0, owed = 0, seed = 7;
    const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    meshes.forEach((m, k) => { const p = m.pos; for (let i = 0; i < sized[k].length; i++) { owed += sized[k][i] / step; while (owed >= 1 && at < n) { owed -= 1; let u = rnd(), v = rnd(); if (u + v > 1) { u = 1 - u; v = 1 - v; } const w = 1 - u - v, ia = m.tri[i * 3], ib = m.tri[i * 3 + 1], ic = m.tri[i * 3 + 2];
      for (let j = 0; j < 3; j++) pos[at * 3 + j] = p[ia * 3 + j] * w + p[ib * 3 + j] * u + p[ic * 3 + j] * v;
      if (col) { let c = m.tone || [200, 200, 200]; if (m.paint && m.uv) { const im = m.paint, s = m.uv[ia * 2] * w + m.uv[ib * 2] * u + m.uv[ic * 2] * v, t = m.uv[ia * 2 + 1] * w + m.uv[ib * 2 + 1] * u + m.uv[ic * 2 + 1] * v, px = Math.min(im.width - 1, Math.floor((s - Math.floor(s)) * im.width)), py = Math.min(im.height - 1, Math.floor((t - Math.floor(t)) * im.height)), o = (py * im.width + px) * 4; c = [im.data[o], im.data[o + 1], im.data[o + 2]]; } else if (m.col) c = [0, 1, 2].map((j) => m.col[ia * 3 + j] * w + m.col[ib * 3 + j] * u + m.col[ic * 3 + j] * v); col[at * 3] = c[0]; col[at * 3 + 1] = c[1]; col[at * 3 + 2] = c[2]; }
      at += 1; } } });
    return { pos: pos.subarray(0, at * 3), col: col && col.subarray(0, at * 3), up };
  };

  const picture = async (bytes, type) => { // Only a browser can open a photo; without one the shape is still read.
    if (typeof createImageBitmap !== "function" || typeof OffscreenCanvas !== "function") return null;
    try { const map = await createImageBitmap(new Blob([bytes], { type })), k = Math.min(1, 2048 / Math.max(map.width, map.height)), w = Math.max(1, Math.round(map.width * k)), h = Math.max(1, Math.round(map.height * k)), g = new OffscreenCanvas(w, h).getContext("2d"); g.drawImage(map, 0, 0, w, h); return g.getImageData(0, 0, w, h); } catch { return null; }
  };

  const ply = (bytes) => {
    let end = -1; for (let i = 0; i < Math.min(bytes.length, 65536); i++) if (bytes[i] === 101 && text(bytes.subarray(i, i + 10)) === "end_header") { end = i; break; } if (end < 0) fail("This PLY file has no header.");
    const parts = [], head = text(bytes.subarray(0, end)).split(/\r?\n/); let format = "ascii";
    for (const line of head) { const w = line.trim().split(/\s+/); if (w[0] === "format") format = w[1]; else if (w[0] === "element") parts.push({ name: w[1], count: Number(w[2]), props: [] }); else if (w[0] === "property") parts.at(-1)?.props.push(w[1] === "list" ? { list: w[2], type: w[3], name: w[4] } : { type: w[1], name: w[2] }); }
    let at = bytes.indexOf(10, end) + 1, pos = null, col = null; const tri = [], little = format !== "binary_big_endian", view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), ascii = format === "ascii", reader = ascii ? lines(bytes, at) : null;
    for (const part of parts) { const isV = part.name === "vertex", isF = part.name === "face", find = (...names) => part.props.findIndex((p) => names.includes(p.name));
      const xyz = [find("x"), find("y"), find("z")], rgb = [find("red", "r", "diffuse_red"), find("green", "g", "diffuse_green"), find("blue", "b", "diffuse_blue")], painted = isV && rgb.every((i) => i >= 0), sh = [find("f_dc_0"), find("f_dc_1"), find("f_dc_2")];
      if (isV && (xyz.some((i) => i < 0) || part.count > 6e7)) fail("This PLY file has no points Franklin can use.");
      if (isV && !ascii && at + part.count * 12 > bytes.length) fail("This PLY file is cut short.");
      if (isV) { pos = new Float32Array(part.count * 3); if (painted || sh.every((i) => i >= 0)) col = new Uint8Array(part.count * 3); }
      const float = painted && /float|double/.test(part.props[rgb[0]].type) ? 255 : painted && /short|16/.test(part.props[rgb[0]].type) ? 1 / 257 : 1;
      if (!ascii && part.props.every((p) => !p.list)) { let stride = 0; const read = part.props.map((p) => { const [n, get] = NUMBERS[p.type] || fail("This PLY file uses a number type Franklin does not know."), o = stride; stride += n; return [o, get]; });
        if (at + stride * part.count > bytes.length) fail("This PLY file is cut short.");
        if (isV) for (let i = 0; i < part.count; i++, at += stride) { for (let j = 0; j < 3; j++) { const [o, get] = read[xyz[j]]; pos[i * 3 + j] = view[get](at + o, little); if (painted) { const [q, g2] = read[rgb[j]]; col[i * 3 + j] = view[g2](at + q, little) * float; } else if (col) { const [q, g2] = read[sh[j]]; col[i * 3 + j] = Math.max(0, Math.min(255, (.5 + .2820948 * view[g2](at + q, little)) * 255)); } } } else at += stride * part.count; continue; }
      for (let i = 0; i < part.count; i++) { let row = null; if (ascii) { const next = reader.next(); if (next.done) fail("This PLY file is cut short."); row = words(bytes, ...next.value).map(Number); } let k = 0; const got = [];
        for (const p of part.props) { const one = (type) => { if (ascii) return row[k++]; const [n, get] = NUMBERS[type]; if (at + n > bytes.length) fail("This PLY file is cut short."); const v = view[get](at, little); at += n; return v; }; if (p.list) { const n = one(p.list), many = []; if (!(n >= 0 && n < 1e4)) fail("This PLY file is damaged."); for (let j = 0; j < n; j++) many.push(one(p.type)); got.push(many); if (isF && /vert/.test(p.name)) for (let j = 2; j < n; j++) tri.push(many[0], many[j - 1], many[j]); } else got.push(one(p.type)); }
        if (isV) for (let j = 0; j < 3; j++) { pos[i * 3 + j] = got[xyz[j]]; if (painted) col[i * 3 + j] = got[rgb[j]] * float; } } }
    if (!pos) fail("This PLY file has no points.");
    if (tri.length) { const n = pos.length / 3; if (tri.some((i) => !(i >= 0 && i < n))) fail("This PLY file is damaged."); return spread([{ pos, col, tri: Uint32Array.from(tri) }], null); }
    return { pos, col, up: null };
  };

  const xyz = (bytes) => { const pos = [], col = []; let colored = null; for (const [a, b] of lines(bytes)) { const w = words(bytes, a, b).map(Number); if (w.length < 3 || !w.slice(0, 3).every(Number.isFinite)) continue; pos.push(w[0], w[1], w[2]); if (colored === null) colored = w.length >= 6; if (colored) { const c = w.slice(w.length >= 7 && w.length < 9 ? w.length - 3 : 3, w.length >= 7 && w.length < 9 ? w.length : 6); col.push(...[0, 1, 2].map((i) => c[i] || 0)); } } let k = 1; if (colored) { let m = 0; for (const v of col) if (v > m) m = v; k = m <= 1 ? 255 : m > 255 ? 1 / 257 : 1; } return { pos: Float32Array.from(pos), col: colored ? Uint8Array.from(col, (v) => Math.max(0, Math.min(255, v * k))) : null, up: null }; };

  const las = (bytes) => { const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), start = v.getUint32(96, true), format = v.getUint8(104), size = v.getUint16(105, true), count = v.getUint32(107, true) || (v.getUint8(25) >= 4 ? Number(v.getBigUint64(247, true)) : 0); if (format > 127) fail("This is a compressed LAZ file. Export it as PLY, OBJ, or GLB instead."); if (start + size * count > bytes.length) fail("This LAS file is cut short."); const scale = [131, 139, 147].map((o) => v.getFloat64(o, true)), paint = { 2: 20, 3: 28, 5: 28, 7: 30, 8: 30, 10: 30 }[format], pos = new Float32Array(count * 3), col = paint ? new Uint8Array(count * 3) : null, first = [0, 1, 2].map((j) => v.getInt32(start + j * 4, true)); for (let i = 0; i < count; i++) { const at = start + i * size; for (let j = 0; j < 3; j++) { pos[i * 3 + j] = (v.getInt32(at + j * 4, true) - first[j]) * scale[j]; if (col) col[i * 3 + j] = v.getUint16(at + paint + j * 2, true) >> 8; } } return { pos, col, up: "z" }; };

  const obj = async (bytes, others) => {
    const pos = [], col = [], uv = [], groups = new Map(), libraries = []; let now = null; const use = (name) => { if (!groups.has(name)) groups.set(name, { name, tri: [], tex: [] }); now = groups.get(name); }; use("");
    for (const [a, b] of lines(bytes)) { const c = bytes[a], n = bytes[a + 1];
      if (c === 118 && n === 32) { const w = words(bytes, a + 2, b).map(Number); pos.push(w[0], w[1], w[2]); if (w.length >= 6) { const k = Math.max(w[3], w[4], w[5]) > 1 ? 1 : 255; while (col.length < pos.length - 3) col.push(200); col.push(w[3] * k, w[4] * k, w[5] * k); } }
      else if (c === 118 && n === 116) { const w = words(bytes, a + 3, b).map(Number); uv.push(w[0], 1 - w[1]); }
      else if (c === 102 && n === 32) { const at = words(bytes, a + 2, b).map((s) => { const [p, t] = s.split("/").map(Number), P = pos.length / 3, V = uv.length / 2; const i = p < 0 ? P + p : p - 1; if (!(i >= 0 && i < P)) fail("This OBJ file is damaged."); return [i, t ? (t < 0 ? V + t : t - 1) : -1]; }); for (let j = 2; j < at.length; j++) for (const [p, t] of [at[0], at[j - 1], at[j]]) { now.tri.push(p); now.tex.push(t); } }
      else if (c === 117) { const w = words(bytes, a, b); if (w[0] === "usemtl") use(w.slice(1).join(" ")); } else if (c === 109) { const w = words(bytes, a, b); if (w[0] === "mtllib") libraries.push(w.slice(1).join(" ")); } }
    const looks = new Map(), base = (name) => name.replaceAll("\\", "/").split("/").pop().toLowerCase(), other = (name) => others.find((f) => base(f.name) === base(name));
    for (const file of libraries.map(other).filter(Boolean)) { let look = null; for (const line of text(file.bytes).split(/\r?\n/)) { const w = line.trim().split(/\s+/); if (w[0] === "newmtl") looks.set(w.slice(1).join(" "), look = {}); else if (look && w[0] === "Kd") look.tone = w.slice(1, 4).map((v) => Number(v) * 255); else if (look && w[0] === "map_Kd") { const image = other(w.at(-1)); if (image) look.paint = await picture(image.bytes, /png$/i.test(image.name) ? "image/png" : "image/jpeg"); } } }
    const points = Float32Array.from(pos), hues = col.length ? (() => { while (col.length < pos.length) col.push(200); return Uint8Array.from(col); })() : null, meshes = [];
    for (const g of groups.values()) if (g.tri.length) { const look = looks.get(g.name) || {}; if (look.paint) { const n = g.tri.length, p = new Float32Array(n * 3), t = new Float32Array(n * 2), tri = new Uint32Array(n); for (let i = 0; i < n; i++) { tri[i] = i; for (let j = 0; j < 3; j++) p[i * 3 + j] = points[g.tri[i] * 3 + j]; const k = g.tex[i]; if (k >= 0) { t[i * 2] = uv[k * 2]; t[i * 2 + 1] = uv[k * 2 + 1]; } } meshes.push({ pos: p, uv: t, tri, paint: look.paint }); } else meshes.push({ pos: points, col: hues, tone: look.tone, tri: Uint32Array.from(g.tri) }); }
    return meshes.length ? spread(meshes, null) : { pos: points, col: hues, up: null };
  };

  const glb = async (bytes) => {
    const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength); let json = null, bin = null; for (let at = 12; at + 8 <= bytes.length;) { const n = v.getUint32(at, true), kind = v.getUint32(at + 4, true), part = bytes.subarray(at + 8, at + 8 + n); if (kind === 0x4e4f534a) json = JSON.parse(text(part)); else if (kind === 0x004e4942 && !bin) bin = part; at += 8 + n + ((4 - (n % 4)) % 4); }
    if (!json || !bin) fail("This GLB file has no model in it."); const squeezed = (json.extensionsRequired || []).find((e) => /draco|meshopt|basisu/i.test(e)); if (squeezed) fail("This GLB file is compressed in a way Franklin cannot open. Export it without compression, or as OBJ or PLY.");
    const TYPES = { 5120: ["getInt8", 1, 127], 5121: ["getUint8", 1, 255], 5122: ["getInt16", 2, 32767], 5123: ["getUint16", 2, 65535], 5125: ["getUint32", 4, 1], 5126: ["getFloat32", 4, 1] }, SIZES = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
    const values = (index) => { const a = json.accessors[index], view = json.bufferViews[a.bufferView], [get, n, most] = TYPES[a.componentType], size = SIZES[a.type], stride = view.byteStride || n * size, from = (view.byteOffset || 0) + (a.byteOffset || 0), out = a.componentType === 5125 || a.type === "SCALAR" ? new Uint32Array(a.count * size) : new Float32Array(a.count * size), d = new DataView(bin.buffer, bin.byteOffset, bin.byteLength), k = a.normalized ? 1 / most : 1; if (from + stride * (a.count - 1) + n * size > bin.length) fail("This GLB file is cut short."); for (let i = 0; i < a.count; i++) for (let j = 0; j < size; j++) out[i * size + j] = d[get](from + i * stride + j * n, true) * k; return { out, size }; };
    const photos = new Map(), photo = async (index) => { if (!photos.has(index)) { const image = json.images?.[json.textures?.[index]?.source], view = image && json.bufferViews[image.bufferView]; photos.set(index, view ? await picture(bin.slice(view.byteOffset || 0, (view.byteOffset || 0) + view.byteLength), image.mimeType) : null); } return photos.get(index); };
    const mul = (a, b) => { const o = new Array(16).fill(0); for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let k = 0; k < 4; k++) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; }, own = (n) => { if (n.matrix) return n.matrix; const [x, y, z, w] = n.rotation || [0, 0, 0, 1], [sx, sy, sz] = n.scale || [1, 1, 1], [tx, ty, tz] = n.translation || [0, 0, 0]; return [(1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0, 2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0, 2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0, tx, ty, tz, 1]; };
    const meshes = [], loose = [], visit = async (index, above, deep = 0) => { if (deep > 60) return; const node = json.nodes[index], m = mul(above, own(node));
      if (node.mesh !== undefined) for (const part of json.meshes[node.mesh].primitives) { if (part.attributes.POSITION === undefined) continue; const { out: p } = values(part.attributes.POSITION), n = p.length / 3, pos = new Float32Array(n * 3); for (let i = 0; i < n; i++) for (let j = 0; j < 3; j++) pos[i * 3 + j] = m[j] * p[i * 3] + m[4 + j] * p[i * 3 + 1] + m[8 + j] * p[i * 3 + 2] + m[12 + j];
        let col = null; if (part.attributes.COLOR_0 !== undefined) { const { out, size } = values(part.attributes.COLOR_0); let most = 0; for (let i = 0; i < out.length; i++) if (out[i] > most) most = out[i]; const k = most > 256 ? 1 / 257 : most > 1.01 ? 1 : 255; col = new Uint8Array(n * 3); for (let i = 0; i < n; i++) for (let j = 0; j < 3; j++) col[i * 3 + j] = Math.min(255, out[i * size + j] * k); }
        if (part.mode === 0) { loose.push({ pos, col }); continue; } if ((part.mode ?? 4) !== 4) continue; const look = json.materials?.[part.material]?.pbrMetallicRoughness || {}, paint = look.baseColorTexture && await photo(look.baseColorTexture.index), uv = paint && part.attributes.TEXCOORD_0 !== undefined ? values(part.attributes.TEXCOORD_0).out : null, tri = part.indices === undefined ? Uint32Array.from({ length: n - (n % 3) }, (_, i) => i) : values(part.indices).out; if (tri.some((i) => i >= n)) fail("This GLB file is damaged."); meshes.push({ pos, col, uv, paint, tone: look.baseColorFactor?.slice(0, 3).map((c) => 255 * Math.pow(c, 1 / 2.2)), tri }); }
      for (const child of node.children || []) await visit(child, m, deep + 1); };
    const roots = json.scenes?.[json.scene || 0]?.nodes || json.nodes.map((_, i) => i), one = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]; for (const root of roots) await visit(root, one);
    if (meshes.length) return spread(meshes, "y"); if (!loose.length) fail("This GLB file has no model in it."); const n = loose.reduce((s, l) => s + l.pos.length, 0), pos = new Float32Array(n), col = loose.every((l) => l.col) ? new Uint8Array(n) : null; let at = 0; for (const l of loose) { pos.set(l.pos, at); if (col) col.set(l.col, at); at += l.pos.length; } return { pos, col, up: "y" };
  };

  const unzip = async (bytes) => {
    const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), files = []; let end = bytes.length - 22, total = 0; while (end >= 0 && v.getUint32(end, true) !== 0x06054b50) end--; if (end < 0) fail("This zip file is damaged.");
    for (let i = 0, at = v.getUint32(end + 16, true), n = v.getUint16(end + 10, true); i < n; i++) { if (v.getUint32(at, true) !== 0x02014b50) fail("This zip file is damaged."); const way = v.getUint16(at + 10, true), packed = v.getUint32(at + 20, true), full = v.getUint32(at + 24, true), a = v.getUint16(at + 28, true), b = v.getUint16(at + 30, true), c = v.getUint16(at + 32, true), from = v.getUint32(at + 42, true), name = text(bytes.subarray(at + 46, at + 46 + a)); at += 46 + a + b + c;
      if (!/\.(glb|obj|ply|xyz|txt|pts|las|mtl|jpe?g|png|json)$/i.test(name) || /(^|\/)(__MACOSX|\._)/.test(name)) continue; total += full; if (total > 1.5e9) fail("This zip file is too large to open."); const start = from + 30 + v.getUint16(from + 26, true) + v.getUint16(from + 28, true), body = bytes.subarray(start, start + packed);
      if (way === 0) files.push({ name, bytes: body }); else if (way === 8) files.push({ name, bytes: new Uint8Array(await new Response(new Blob([body]).stream().pipeThrough(new DecompressionStream("deflate-raw"))).arrayBuffer()) }); else fail("This zip file is packed in a way Franklin cannot open."); }
    return files;
  };

  const read = async (name, bytes) => {
    const kind = name.toLowerCase().split(".").pop(), start = text(bytes.subarray(0, 4)); let cloud;
    if (kind === "json" || /^\s*[{[]/.test(start)) { let file = null; try { file = JSON.parse(text(bytes)); } catch { fail("This JSON file is damaged."); } if (!globalThis.scanRooms?.isRoom(file)) fail("This JSON file is not a room made by Apple's room scanner."); return { rooms: file }; }
    if (start === "PK\u0003\u0004") { if (kind === "usdz") fail("Franklin cannot open USDZ files. In the scanning app, export the same scan as GLB, OBJ, PLY, or RoomPlan JSON."); const files = await unzip(bytes);
      for (const file of files.filter((f) => /\.json$/i.test(f.name))) { let room = null; try { room = JSON.parse(text(file.bytes)); } catch { continue; } if (globalThis.scanRooms?.isRoom(room)) return { rooms: room }; }
      const main = ["glb", "obj", "ply", "las", "xyz", "pts", "txt"].map((e) => files.filter((f) => f.name.toLowerCase().endsWith(`.${e}`)).sort((a, b) => b.bytes.length - a.bytes.length)[0]).find(Boolean); if (!main) fail("No scan was found in this zip file."); cloud = /\.obj$/i.test(main.name) ? await obj(main.bytes, files) : (await read(main.name, main.bytes)); }
    else if (start === "glTF") cloud = await glb(bytes); else if (/^ply/.test(start)) cloud = ply(bytes); else if (start === "LASF") cloud = las(bytes); else if (kind === "obj") cloud = await obj(bytes, []); else if (["xyz", "txt", "pts", "csv", "asc"].includes(kind)) cloud = xyz(bytes); else fail("Franklin can read GLB, OBJ, PLY, XYZ, and LAS scans, or a zip of one. In the scanning app, choose one of those when you export.");
    // Drop broken points, and thin very large clouds evenly.
    const n = cloud.pos.length / 3; let good = 0; const step = Math.max(1, n / 8e6), pos = new Float32Array(Math.ceil(n / step) * 3), col = cloud.col ? new Uint8Array(pos.length) : null; for (let f = 0; f < n; f += step) { const i = Math.floor(f) * 3; if (Number.isFinite(cloud.pos[i] + cloud.pos[i + 1] + cloud.pos[i + 2])) { for (let j = 0; j < 3; j++) { pos[good * 3 + j] = cloud.pos[i + j]; if (col) col[good * 3 + j] = cloud.col[i + j]; } good++; } }
    if (good < 500) fail("There are too few points in this file to read a home from."); return { pos: pos.subarray(0, good * 3), col: col && col.subarray(0, good * 3), up: cloud.up };
  };
  globalThis.scanFiles = { read };
})();
