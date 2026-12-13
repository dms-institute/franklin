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

import {
  reconstruct,
  silhouette,
} from "../../src/physical_agent/hardware/static/parts/scan.js";
import { coachwork } from "../../src/physical_agent/hardware/static/parts/coachwork.js";
import {
  parseLibrary,
  referenceMesh,
  scaledMesh,
} from "../../src/physical_agent/hardware/static/parts/library.js";
import {
  brief,
  propose,
} from "../../src/physical_agent/hardware/static/parts/coach.js";
const pixels = new Uint8ClampedArray(100 * 100 * 4);
assert.throws(() => silhouette(pixels, 100, 100, 35));
for (let y = 10; y < 90; y++)
  for (let x = 30; x < 70; x++)
    pixels.fill(255, 4 * (y * 100 + x), 4 * (y * 100 + x + 1));
const outline = silhouette(pixels, 100, 100, 35);
assert.equal(outline.length, 80);
const views = Array.from({ length: 24 }, () => outline);
const scanned = reconstruct(views, 80);
const volume = closed(scanned);
assert(Math.abs(volume / (Math.PI * 400 * 80) - 1) < 0.02);
assert.throws(() => reconstruct(views, NaN));
assert.throws(() => reconstruct([outline.slice(0, 45), ...views], 80));
assert.throws(() =>
  reconstruct(
    views.map(() => outline.map(() => [3, 6])),
    80,
  ),
);
const scanFeature = importSTL(new TextEncoder().encode(stl([scanned])).buffer);
assert.equal(
  build({ ...base, blank: true, features: [scanFeature] }).pieces,
  1,
);
const records = parseLibrary([
  { ...spec, identity: "Sample", source: "Measured fixture" },
]);
assert.throws(() => parseLibrary([...records, ...records]));
assert.throws(() => parseLibrary([{ ...records[0], source: "" }]));
const reference = referenceMesh(
  new TextEncoder().encode(
    stl([mesh({ kind: "Plate", w: 400, d: 160, h: 160, t: 1 })]),
  ).buffer,
);
assert.equal(scaledMesh(reference, spec).faces.length, 12);
assert.throws(() => scaledMesh(reference, { ...spec, W: 550 }));
for (const style of ["Crossover", "Saloon", "Hatchback"])
  for (const part of coachwork(spec, [20, 100, 150], style)) closed(part);
assert.equal(build(preset("Desk caddy", 152, 94, 37, 3)).pieces, 1);
assert.deepEqual(
  brief("pencil cup 8 cm diameter 10 cm tall", { "Round bin": [60, 60, 50, 2] })
    .sizes,
  [80, 80, 100, 2],
);
const fetchBefore = globalThis.fetch;
try {
  const step = { guidance: "Show the whole object.", observations: "Unknown scale" };
  globalThis.fetch = async (_, options) => {
    const body = JSON.parse(options.body);
    assert.match(body.system, /one useful photo at a time/);
    if (body.images) assert.match(body.prompt, /Unknown scale/);
    return { ok: true, json: async () => ({
      response: JSON.stringify(body.images ? base : step),
    }) };
  };
  const request = { print: true, prompt: "It broke", verify: build };
  const first = await propose(request);
  assert.deepEqual(first, step);
  await propose({ ...request, history: [first], image: "frame" });
  let count = 0;
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({
      response: JSON.stringify(++count === 1 ? { ...base, h: -1 } : base),
    }),
  });
  await propose({ prompt: "a plate", model: "test", verify: build });
  assert.equal(count, 2);
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({ response: "invalid JSON" }),
  });
  await assert.rejects(
    propose({ prompt: "a plate", model: "test", verify: build }),
    /twice/,
  );
} finally {
  globalThis.fetch = fetchBefore;
}
