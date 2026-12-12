import assert from "node:assert/strict";
import {writeFile} from "node:fs/promises";
import {webcrypto} from "node:crypto";

import {alternatives, build, componentAlternatives, swap, design, printMesh, readDesign, simulate} from "../../src/physical_agent/hardware/static/drones/model.mjs";
import {makePackage, stl} from "../../src/physical_agent/hardware/static/drones/export.mjs";

globalThis.crypto ??= webcrypto;

function assertOrientedClosedMesh(part) {
  const edges = new Map();
  let volume = 0;
  for (const [a, b, c] of printMesh(part)) {
    volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) +
      a[1] * (b[2] * c[0] - b[0] * c[2]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6;
    const keys = [a, b, c].map((point) => point.map((v) => Math.round(v * 1e5)).join(","));
    assert.equal(new Set(keys).size, 3, part.name);
    for (let i = 0; i < 3; i++) {
      const pair = [keys[i], keys[(i + 1) % 3]];
      const direction = pair[0] < pair[1] ? 1 : -1;
      const key = pair.sort().join("|");
      const [count, winding] = edges.get(key) ?? [0, 0];
      edges.set(key, [count + 1, winding + direction]);
    }
  }
  assert(volume > 0, `${part.name}: triangle normals must point outward`);
  for (const [count, winding] of edges.values()) {
    assert.equal(count, 2, `${part.name}: each edge belongs to two faces`);
    assert.equal(winding, 0, `${part.name}: adjacent face directions must agree`);
  }
}

for (const type of ["fixed", "hybrid", "quad"]) {
  for (const preset of ["trainer", "compact", "glide"]) {
    const project = design(type, preset);
    assert.deepEqual(readDesign(JSON.parse(JSON.stringify(project))), project);
    const model = build(project);
    assert.equal(model.physical_validation, false);
    assert.equal(simulate(project, model).weight, null);
    assert(alternatives(project).length >= 2);
    for (const item of model.parts) assertOrientedClosedMesh(item);
  }
}

const legacy = design("quad");
delete legacy.components;
assert.deepEqual(readDesign(legacy).components, {});
assert.throws(() => readDesign({...legacy, components: {lift: "unknown"}}), /component/);
let configured = swap(design("hybrid"), "lift", "sport");
configured = swap(configured, "forward", "heavy");
configured = swap(configured, "pack", "standard");
configured = swap(configured, "esc", "light");
configured.inputs = {mass: 400, thrust: 4};
assert.deepEqual(readDesign(JSON.parse(JSON.stringify(configured))), configured);
assert.equal(simulate(configured).totalMass, 400 + 4 * 32 + 200 + 180 + 5 * 8);
const lighter = swap(configured, "lift", "micro");
assert.equal(lighter.values.motor, "9");
assert.equal(lighter.values.noseMotor, "25");
assert.equal(lighter.inputs.thrust, undefined);
assert(simulate(lighter).hoverPower < simulate(configured).hoverPower);
assert.equal(swap(lighter, "pack", "").inputs.mass, undefined);
assert(componentAlternatives(configured).some(row => row.candidate.components.lift === "micro"));
lighter.values.motor = "19";
lighter.values.trayWidth = 22;
const mismatch = build(lighter);
for (const label of ["Lift motors mount", "Battery footprint"]) {
  assert.equal(mismatch.checks.find(check => check.label === label).pass, false);
}

const badQuad = design("quad");
badQuad.values.wheelbase = 120;
badQuad.values.prop = 8;
badQuad.values.bedX = badQuad.values.bedY = 100;
assert.equal(build(badQuad).checks.find(({label}) => label === "Adjacent rotor discs").pass, false);
const olderProject = design();
delete olderProject.values.trayLength;
delete olderProject.values.trayWidth;
assert.equal(readDesign(olderProject).values.trayLength, 74);
const wing = design();
wing.values.chord = 245;
wing.values.bedX = wing.values.bedY = 100;
assert.equal(build(wing).checks[0].pass, false);
wing.inputs = {mass: 850, speed: 13, cd0: 0.035};
const estimate = simulate(wing);
assert.equal(estimate.sweep.length, 15);
assert(estimate.drag > 0 && estimate.liftCoefficient > 0);
assert.throws(() => readDesign({...wing, inputs: {mass: -1}}), /Invalid analysis input/);

const quad = design("quad");
quad.inputs = {mass: 640, thrust: 3};
const model = build(quad);
assert(simulate(quad, model).thrustRatio > 1);
const center = model.parts.find(({name}) => name === "center-plate");
assert.equal(stl(center).byteLength, 84 + center.triangles.length * 50);
const archive = await makePackage(quad, model);
await writeFile(process.argv[2], Buffer.from(await archive.arrayBuffer()));
