// Photographs of the Everything models. Franklin Light traces exact solids, so nothing here is made of triangles.
import "../classical/franklin-light.js?v=7";
import "../classical/franklin-rover.js?v=1";
import "../classical/franklin-drone.js?v=1";

// The glow in the air is the solved field itself: 1 steady conduction, 2 screened potential, 3 Gaussian spread, 4 pressure wave.
const air = `
  float kind = law.x, r = length(p - core.xyz), amount = 0.;
  if (kind < 1.5) amount = max(core.w / max(r, core.w) - core.w / law.y, 0.) / (1. - core.w / law.y) * step(r, law.y);
  else if (kind < 2.5) amount = core.w / max(r, core.w) * exp(-max(r - core.w, 0.) / law.y);
  else if (kind < 3.5) amount = exp(-r * r / (2. * law.y * law.y));
  else { vec3 q = abs(p - vec3(0., 0., core.z)); if (q.x > .149 || q.y > .0445 || q.z > .043) return vec4(0.);
    amount = p.x < 0. ? cos(law.y * p.x) - law.z * cos(-law.y * p.x) : core.w * cos(law.y * p.x); amount = max(amount, 0.); amount *= amount; }
  return vec4(hue, amount);`;

function build(photo) {
  const light = globalThis.FranklinLight;
  if (photo.object === "drone") return light.build(light.drone(photo.count, photo.diameter_m));
  if (photo.object) return light.build(light.objects[photo.object]);
  const parts = photo.parts.flatMap(({balls, at, mat, ...part}) => balls === undefined
    ? [at ? {...part, mat, at} : {...part, mat}]
    : Array.from({length: at.length / 3}, (_, i) => ({mat, ball: [at.slice(i * 3, i * 3 + 3), [balls, balls, balls]]})));
  return light.build({materials: photo.materials, parts});
}

const START = .82; // Leaves room for the panels.

// Lies over Studio's own canvas. Null when this browser cannot trace, and the plain scene stays in view.
export function mountPhoto(viewport) {
  const canvas = document.createElement("canvas");
  canvas.className = "everything-photo";
  canvas.tabIndex = 0;
  canvas.hidden = true;
  canvas.setAttribute("role", "img");
  viewport.append(canvas);
  let drawn, solids, frame, zoom = START, shown = "";
  try {
    drawn = globalThis.FranklinLight.view(canvas, {
      volume: air, uniforms: "uniform vec4 core, law; uniform vec3 hue;", yaw: -2.6, pitch: .42, passes: 200,
    });
  } catch (error) {
    console.warn("Franklin Light:", error);
    canvas.remove();
    return null;
  }
  function bounds(photo) {
    const [low, high] = photo.space ?? [Math.min, Math.max].map((pick, side) => [0, 1, 2].map((axis) =>
      solids.reduce((value, item) => pick(value, (side ? item.high : item.low)[axis]), side ? -Infinity : Infinity)));
    return {low, high};
  }
  // The view frames whatever space it is given, so a smaller space is a closer look at the same middle.
  function closer() {
    const middle = frame.low.map((value, axis) => axis === 2 ? value + (frame.high[2] - value) * .45 : (value + frame.high[axis]) / 2);
    drawn.show(solids, {
      low: frame.low.map((value, axis) => middle[axis] + (value - middle[axis]) / zoom),
      high: frame.high.map((value, axis) => middle[axis] + (value - middle[axis]) / zoom),
    });
  }
  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    const next = Math.min(4, Math.max(.6, zoom * Math.exp(-event.deltaY * .0012)));
    if (next === zoom) return;
    zoom = next;
    closer();
  }, {passive: false});
  canvas.addEventListener("dblclick", () => { zoom = START; closer(); });
  return {
    show(photo, label) {
      canvas.hidden = !photo;
      viewport.classList.toggle("everything-photographed", Boolean(photo));
      if (!photo) return;
      canvas.setAttribute("aria-label", `${label}. Drag to turn, scroll to zoom.`);
      const next = JSON.stringify(photo);
      if (next === shown) return;
      shown = next;
      solids = build(photo);
      frame = bounds(photo);
      zoom = START;
      closer();
      const glow = photo.air;
      drawn.air(glow?.thickness ?? 0, {
        core: glow?.core ?? [0, 0, 0, 1], law: glow?.law ?? [1, 2, 0, 0], hue: glow?.hue ?? [0, 0, 0], scale: photo.scale ?? 1,
      });
    },
  };
}
