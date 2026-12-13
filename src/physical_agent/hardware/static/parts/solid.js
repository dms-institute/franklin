import init from "./manifold.js";
import { mesh, validate } from "./geometry.js?v=7";
const kernel = await init();
kernel.setup();
const { Manifold: M, Mesh } = kernel;
export const shapes = [
  "Box",
  "Cylinder",
  "Cone",
  "Sphere",
  "Hexagon",
  "Rounded box",
  "Sketch",
  "STL",
];
export const feature = (shape = "Box", op = "Join") => ({
  shape,
  op,
  w: 20,
  d: 20,
  h: 10,
  x: 0,
  y: 0,
  z: 0,
  rx: 0,
  ry: 0,
  rz: 0,
});
function check(f) {
  if (
    !shapes.includes(f.shape) ||
    !["Join", "Cut", "Intersect"].includes(f.op) ||
    ![f.w, f.d, f.h].every(
      (x) => Number.isFinite(x) && x >= 0.1 && x <= 2000,
    ) ||
    ![f.x, f.y, f.z, f.rx, f.ry, f.rz].every(
      (x) => Number.isFinite(x) && Math.abs(x) <= 5000,
    )
  )
    throw Error("Check feature dimensions, position and rotation.");
  if (
    f.shape === "Sketch" &&
    (!Array.isArray(f.path) ||
      f.path.length < 3 ||
      f.path.length > 300 ||
      !f.path.every(
        (p) =>
          Array.isArray(p) &&
          p.length === 2 &&
          p.every((x) => Number.isFinite(x) && x >= 0 && x <= 1),
      ))
  )
    throw Error("Trace at least three distinct points.");
  if (
    f.shape === "STL" &&
    (!Array.isArray(f.tris) ||
      f.tris.length < 36 ||
      f.tris.length > 360000 ||
      f.tris.length % 9 ||
      !f.tris.every((x) => Number.isFinite(x) && Math.abs(x) <= 1))
  )
    throw Error("Invalid STL data.");
}
export function build(part) {
  validate(part);
  const features = part.features || [];
  if (!Array.isArray(features) || features.length > 40)
    throw Error("Use up to 40 features.");
  const owned = [],
    hold = (o) => {
      owned.push(o);
      return o;
    };
  const from = (v, f) => {
    const m = new Mesh({
      numProp: 3,
      vertProperties: new Float32Array(v),
      triVerts: new Uint32Array(f),
    });
    m.merge();
    return hold(M.ofMesh(m));
  };
  try {
    const raw = mesh(part);
    let solid = part.blank ? null : from(raw.vertices.flat(), raw.faces.flat());
    if (solid) solid = hold(solid.translate([-part.w / 2, -part.d / 2, 0]));
    for (const f of features) {
      check(f);
      const { w, d, h, shape } = f;
      let s;
      if (shape === "Box")
        s = hold(hold(M.cube([w, d, h])).translate([-w / 2, -d / 2, 0]));
      if (shape === "Cylinder" || shape === "Hexagon" || shape === "Cone")
        s = hold(
          hold(
            M.cylinder(
              h,
              1,
              shape === "Cone" ? 0 : 1,
              shape === "Hexagon" ? 6 : 64,
            ),
          ).scale([w / 2, d / 2, 1]),
        );
      if (shape === "Sphere")
        s = hold(
          hold(hold(M.sphere(1, 32)).scale([w / 2, d / 2, h / 2])).translate([
            0,
            0,
            h / 2,
          ]),
        );
      if (shape === "Rounded box") {
        const r = Math.min(w, d) * 0.16,
          loop = [];
        for (let j = 0; j < 4; j++)
          for (let i = 0; i <= 8; i++) {
            const a = ((j + i / 8) * Math.PI) / 2;
            loop.push([
              (j === 0 || j === 3 ? 1 : -1) * (w / 2 - r) + r * Math.cos(a),
              (j < 2 ? 1 : -1) * (d / 2 - r) + r * Math.sin(a),
            ]);
          }
        s = hold(M.extrude([loop], h));
      }
      if (shape === "Sketch")
        s = hold(
          M.extrude(
            [f.path.map(([x, y]) => [(x - 0.5) * w, (y - 0.5) * d])],
            h,
          ),
        );
      if (shape === "STL")
        s = from(
          f.tris.map((v, i) => v * [w, d, h][i % 3]),
          Array.from({ length: f.tris.length / 3 }, (_, i) => i),
        );
      s = hold(hold(s.rotate([f.rx, f.ry, f.rz])).translate([f.x, f.y, f.z]));
      if (!solid && f.op !== "Join")
        throw Error("The first feature must add material.");
      solid = solid
        ? hold(
            f.op === "Join"
              ? solid.add(s)
              : f.op === "Cut"
                ? solid.subtract(s)
                : solid.intersect(s),
          )
        : s;
      if (solid.isEmpty() || solid.numTri() > 80000)
        throw Error("Empty or too complex. Check overlapping features.");
    }
    if (!solid || solid.status() !== "NoError")
      throw Error("A closed solid is required.");
    const { min, max } = solid.boundingBox(),
      [w, d, h] = max.map((v, i) => v - min[i]);
    const box = { kind: "Plate", w, d, h, t: 1 };
    validate(box);
    const m = solid.getMesh(),
      vertices = [],
      faces = [];
    for (let i = 0; i < m.vertProperties.length; i += m.numProp)
      vertices.push(min.map((v, j) => m.vertProperties[i + j] - v));
    for (let i = 0; i < m.triVerts.length; i += 3)
      faces.push(Array.from(m.triVerts.slice(i, i + 3)));
    const pieces = solid.decompose();
    pieces.forEach(hold);
    return {
      box,
      vertices,
      faces,
      volume: solid.volume(),
      area: solid.surfaceArea(),
      pieces: pieces.length,
      min,
    };
  } finally {
    owned.reverse().forEach((o) => o.delete());
  }
}
export function importSTL(buffer) {
  const data = new DataView(buffer),
    tris = [];
  if (buffer.byteLength > 8000000) throw Error("STL exceeds 8 MB.");
  if (
    buffer.byteLength >= 84 &&
    84 + 50 * data.getUint32(80, true) === buffer.byteLength
  ) {
    for (let start = 96; start < buffer.byteLength; start += 50)
      for (let i = 0; i < 9; i++)
        tris.push(data.getFloat32(start + 4 * i, true));
  } else
    for (const hit of new TextDecoder()
      .decode(buffer)
      .matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/gi))
      tris.push(...hit.slice(1).map(Number));
  if (!tris.length || tris.length > 360000 || tris.length % 9)
    throw Error("Use a closed STL with at most 40,000 triangles.");
  const min = [Infinity, Infinity, Infinity],
    max = min.map(() => -Infinity);
  tris.forEach((v, i) => {
    const j = i % 3;
    min[j] = Math.min(min[j], v);
    max[j] = Math.max(max[j], v);
  });
  const size = max.map((v, j) => v - min[j]),
    [w, d, h] = size;
  const f = {
    ...feature("STL"),
    w,
    d,
    h,
    tris: tris.map(
      (v, i) => (v - min[i % 3]) / size[i % 3] - (i % 3 === 2 ? 0 : 0.5),
    ),
  };
  check(f);
  return f;
}
export function preset(name, w, d, h, t) {
  const p = { kind: "Tray", w, d, h, t, features: [] };
  function add(shape, op, a, b, c, x = 0, y = 0, z = 0) {
    p.features.push({ ...feature(shape, op), w: a, d: b, h: c, x, y, z });
  }
  if (name === "Desk caddy") {
    p.blank = true;
    add("Rounded box", "Join", w, d, h);
    const left = (w - 3 * t) * 0.56,
      right = w - 3 * t - left;
    add("Rounded box", "Cut", left, d - 2 * t, h, -w / 2 + t + left / 2, 0, t);
    for (const sign of [-1, 1])
      add(
        "Rounded box",
        "Cut",
        right,
        (d - 3 * t) / 2,
        h,
        w / 2 - t - right / 2,
        (sign * (d - t)) / 4,
        t,
      );
  } else if (name === "Organizer") {
    add("Box", "Join", t, d, h, 0);
    add("Box", "Join", w, t, h);
  } else if (name === "Cable comb") {
    p.kind = "Plate";
    for (let i = -2; i <= 2; i++)
      add("Cylinder", "Cut", w / 10, w / 10, h + 2, (i * w) / 6, d / 2, -1);
  } else if (name === "Round bin") {
    p.blank = true;
    add("Cylinder", "Join", w, d, h);
    add("Cylinder", "Cut", w - 2 * t, d - 2 * t, h, 0, 0, t);
  } else if (name === "Ventilated tray") {
    for (let i = -3; i <= 3; i++)
      add("Rounded box", "Cut", w / 16, d * 0.65, t + 2, (i * w) / 9, 0, -1);
  } else if (name === "Bezel") {
    p.blank = true;
    add("Rounded box", "Join", w, d, h);
    add("Rounded box", "Cut", w - 2 * t, d - 2 * t, h + 2, 0, 0, -1);
  } else if (name === "Knob") {
    p.blank = true;
    add("Cylinder", "Join", w, d, h);
    add("Cylinder", "Cut", w * 0.4, d * 0.4, h * 0.8, 0, 0, -1);
  } else p.kind = name;
  return p;
}
