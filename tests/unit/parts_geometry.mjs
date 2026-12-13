import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import {
  mesh,
  kinds,
  fit,
  vehicleModel,
  pack,
  placed,
  stl,
  threeMF,
} from "../../src/physical_agent/hardware/static/parts/geometry.js";
function closed({ vertices, faces }) {
  const edges = new Set();
  let volume = 0;
  for (const face of faces) {
    const [a, b, c] = face.map((i) => vertices[i]);
    for (let i = 0; i < 3; i++) {
      const j = (i + 1) % 3,
        k = (i + 2) % 3;
      volume += (a[i] * (b[j] * c[k] - b[k] * c[j])) / 6;
      const key = face[i] + ":" + face[j];
      assert(!edges.has(key));
      edges.add(key);
    }
  }
  for (const key of edges)
    assert(edges.has(key.split(":").reverse().join(":")));
  assert(volume > 0);
  return volume;
}
const part = fit("Tray", 91, 41, 12, 2, 0.5);
assert.deepEqual(part, { kind: "Tray", w: 90, d: 40, h: 12, t: 2 });
assert.equal(fit("Cover", 91, 41, 12, 2, 0.5).w, 96);
assert.throws(() => fit("Plate", 1, 1, 1, 1, 2));
for (const kind of kinds) closed(mesh({ ...part, kind }));
assert(Math.abs(closed(mesh(part)) - (90 * 40 * 12 - 86 * 36 * 10)) < 1e-6);
for (const model of vehicleModel({ L: 4089, W: 1694, H: 1526, B: 2517 }))
  closed(model);
assert.throws(() => vehicleModel({ L: 100, W: 60, H: 50, B: 120 }));
assert.throws(() => mesh({ ...part, t: 20 }));
assert.throws(() => mesh({ ...part, h: NaN }));
assert.throws(() => pack([part], [90, 40, 11]));
assert.throws(() => pack([part], [89, 89, 12]));
assert.throws(() => pack([part], [90, 40, 12], -1));
assert(pack([part], [40, 90, 12])[0][0].rotate);
const plates = pack([part, part, part], [90, 84, 12]);
assert.equal(plates.length, 2);
assert.equal(plates[0][1].y, 44);
const objects = plates[0].map(placed);
const points = stl(objects)
  .split("\n")
  .filter((line) => line.startsWith("vertex "))
  .map((s) => s.split(" ").slice(1).map(Number));
assert.deepEqual(
  [0, 1, 2].map((i) => Math.max(...points.map((p) => p[i]))),
  [90, 84, 12],
);
writeFileSync("plate.3mf", threeMF(objects));

import {
  build,
  feature,
  importSTL,
  preset,
} from "../../src/physical_agent/hardware/static/parts/solid.js";
const base = preset("Plate", 100, 70, 5, 1);
for (const name of [
  "Round bin",
  "Organizer",
  "Bezel",
  "Ventilated tray",
  "Cable comb",
  "Knob",
]) {
  const shape = build(preset(name, 100, 70, 20, 2));
  assert(shape.volume > 0);
  assert.equal(shape.pieces, 1);
}
const hole = { ...feature("Cylinder", "Cut"), w: 10, d: 10, h: 10, z: -1 };
const cut = build({ ...base, features: [hole] });
assert(Math.abs(cut.volume - (35000 - 125 * Math.PI)) < 1);
const clipped = build({
  ...base,
  features: [{ ...feature("Box", "Intersect"), w: 25, d: 25 }],
});
assert.equal(Math.round(clipped.volume), 3125);
assert.throws(() =>
  build({ ...base, features: [{ ...hole, w: 300, d: 300 }] }),
);
assert.throws(() => build({ ...base, features: [{ ...hole, x: NaN }] }));
const traced = {
  ...feature("Sketch"),
  path: [
    [0, 0],
    [1, 0],
    [0, 1],
  ],
  w: 90,
  d: 50,
  h: 4,
};
const triangle = build({ ...base, blank: true, features: [traced] });
assert.equal(Math.round(triangle.volume), 9000);
const imported = importSTL(new TextEncoder().encode(stl([cut])).buffer);
const roundTrip = build({ ...base, blank: true, features: [imported] });
assert(Math.abs(cut.volume - roundTrip.volume) < 0.02);
assert.throws(() => importSTL(new ArrayBuffer(3)));
const spec = {
  L: 4000,
  W: 1600,
  H: 1600,
  B: 2500,
  overhang: 810,
  diameter: 580,
  roofStart: 1400,
  roofEnd: 3100,
};
const wheel = vehicleModel(spec)[1];
assert.equal(Math.min(...wheel.vertices.map((v) => v[0])), 520);
assert.throws(() => vehicleModel({ ...spec, overhang: 200 }));
