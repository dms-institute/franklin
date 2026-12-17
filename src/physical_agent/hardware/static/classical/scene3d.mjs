// 3D view of the classical solver results. Geometry is schematic; colors and
// particle speeds are driven by the solver report (flow, pressure, temperature,
// field), so the picture changes when the numbers do.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const LOW = new THREE.Color("#3fc8ff");   // suction / slow air
const MID = new THREE.Color("#8b7dff");
const HIGH = new THREE.Color("#ff5fa2");  // pressurised / fast air
const LEAK = new THREE.Color("#4fe3b5");

function ramp(t) {
  t = Math.min(1, Math.max(0, t));
  return t < 0.5 ? LOW.clone().lerp(MID, t * 2) : MID.clone().lerp(HIGH, (t - 0.5) * 2);
}
function heat(celsius) {
  // 20 °C cool grey-blue → 80 °C hot orange-red
  const t = Math.min(1, Math.max(0, (celsius - 20) / 60));
  return new THREE.Color("#4a6a80").lerp(new THREE.Color("#ff6a2a"), t);
}

// opts.viewport: Franklin Studio's window.franklinViewport. In that mode the
// scene draws transparently over the CAD viewport, follows its Z-up metric
// camera, and has no grid, fog or controls of its own.
export function createScene(host, opts = {}) {
  const vp = opts.viewport;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: Boolean(vp) });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor("#0b1115", vp ? 0 : 1);
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  if (!vp) scene.fog = new THREE.Fog("#0b1115", 14, 32);
  const camera = new THREE.PerspectiveCamera(42, 1, 0.05, 100);
  const controls = vp ? null : new OrbitControls(camera, renderer.domElement);
  if (controls) controls.enableDamping = true;
  // Content is authored Y-up in display units; the viewport is Z-up metres.
  const root = new THREE.Group();
  if (vp) root.rotation.x = Math.PI / 2;
  scene.add(root);
  scene.add(new THREE.HemisphereLight("#cfe8ff", "#10161a", 1.4));
  const sun = new THREE.DirectionalLight("#ffffff", 1.6);
  sun.position.set(4, 8, 5);
  scene.add(sun);
  const grid = new THREE.GridHelper(24, 24, "#24343b", "#1a262b");
  grid.position.y = -1.6;
  if (!vp) scene.add(grid);

  let model = null;   // THREE.Group for current scenario
  let tick = null;    // per-frame animation callback
  const clock = new THREE.Clock();
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

  function resize() {
    if (vp) {
      const { width, height } = vp.canvas.getBoundingClientRect();
      renderer.setSize(width, height, false);
      Object.assign(renderer.domElement.style, { width: `${width}px`, height: `${height}px` });
      return;
    }
    const { width } = host.getBoundingClientRect();
    const height = Math.max(260, Math.min(440, width * 0.5));
    renderer.setSize(width, height, false);
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = `${height}px`;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(vp ? vp.canvas : host);
  resize();

  renderer.setAnimationLoop(() => {
    const dt = Math.min(clock.getDelta(), 0.05);
    if (tick && !reduced) tick(dt);
    if (vp) {
      const m = vp.matrices();
      camera.matrixAutoUpdate = false;
      camera.projectionMatrix.fromArray(m.proj);
      camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
      camera.matrixWorldInverse.fromArray(m.view);
      camera.matrixWorld.copy(camera.matrixWorldInverse).invert();
    } else controls.update();
    renderer.render(scene, camera);
  });

  function replace(group, cam, target, metres = 0.03) {
    if (model) {
      root.remove(model);
      model.traverse((o) => { o.geometry?.dispose(); o.material?.dispose?.(); });
    }
    model = group;
    root.add(group);
    if (vp) {
      // Sit the model on the ground plane at real-ish size, then frame it.
      root.scale.setScalar(metres);
      root.position.set(0, 0, 1.6 * metres);
      group.traverse((o) => { if (o.isPoints && !o.userData.scaled) { o.material.size *= metres; o.userData.scaled = true; } });
      root.updateMatrixWorld(true);
      // Frame the model's bounding sphere with Franklin's own field of view.
      const sphere = new THREE.Box3().setFromObject(group).getBoundingSphere(new THREE.Sphere());
      const halfFov = Math.atan(1 / vp.matrices().proj[5]);
      vp.frame([sphere.center.x, sphere.center.y, sphere.center.z], (sphere.radius / Math.sin(halfFov)) * 0.9);
    } else {
      camera.position.set(...cam);
      controls.target.set(...target);
    }
  }

  // Particle stream along a polyline path. `segments` give per-segment color
  // and relative speed; update() changes them without rebuilding geometry.
  function stream(points, count, radius) {
    const curve = new THREE.CatmullRomCurve3(points, false, "centripetal", 0.1);
    const geometry = new THREE.BufferGeometry();
    const pos = new Float32Array(count * 3);
    const col = new Float32Array(count * 3);
    geometry.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    geometry.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const material = new THREE.PointsMaterial({
      size: 0.09, vertexColors: true, transparent: true, opacity: 0.95,
      blending: THREE.AdditiveBlending, depthWrite: false,
    });
    const points3 = new THREE.Points(geometry, material);
    const seeds = Array.from({ length: count }, () => ({
      u: Math.random(), a: Math.random() * Math.PI * 2, r: Math.sqrt(Math.random()) * radius,
    }));
    const state = { speed: 0.2, colorAt: () => LOW };
    const tangent = new THREE.Vector3(), normal = new THREE.Vector3(), binormal = new THREE.Vector3();
    const up = new THREE.Vector3(0, 1, 0);
    function place() {
      seeds.forEach((s, i) => {
        const p = curve.getPointAt(s.u);
        curve.getTangentAt(s.u, tangent);
        normal.crossVectors(tangent, up);
        if (normal.lengthSq() < 1e-6) normal.set(1, 0, 0);
        normal.normalize();
        binormal.crossVectors(tangent, normal).normalize();
        const scale = s.radiusScale ? s.radiusScale(s.u) : 1;
        p.addScaledVector(normal, Math.cos(s.a) * s.r * scale).addScaledVector(binormal, Math.sin(s.a) * s.r * scale);
        pos.set([p.x, p.y, p.z], i * 3);
        const c = state.colorAt(s.u);
        col.set([c.r, c.g, c.b], i * 3);
      });
      geometry.attributes.position.needsUpdate = true;
      geometry.attributes.color.needsUpdate = true;
    }
    return {
      object: points3, state, seeds, place,
      step(dt) {
        const v = state.speed * dt;
        seeds.forEach((s) => {
          const local = state.speedAt ? state.speedAt(s.u) : 1;
          s.u += v * local;
          if (s.u >= 1) { s.u -= 1; s.a = Math.random() * Math.PI * 2; }
        });
        place();
      },
    };
  }

  function label(text, color = "#c9f3ff") {
    const canvas = document.createElement("canvas");
    canvas.width = 512; canvas.height = 96;
    const ctx = canvas.getContext("2d");
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthTest: false }));
    sprite.scale.set(2.4, 0.45, 1);
    sprite.renderOrder = 10;
    sprite.set = (value) => {
      ctx.clearRect(0, 0, 512, 96);
      ctx.fillStyle = "rgba(11,17,21,.78)";
      ctx.beginPath(); ctx.roundRect(4, 8, 504, 80, 14); ctx.fill();
      let size = 36;
      do { ctx.font = `600 ${size}px system-ui, sans-serif`; size -= 2; } while (ctx.measureText(value).width > 480 && size > 16);
      ctx.fillStyle = color; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(value, 256, 50);
      texture.needsUpdate = true;
    };
    sprite.set(text);
    return sprite;
  }

  // ---------------------------------------------------------------- vacuum
  function buildVacuum() {
    const g = new THREE.Group();
    const glass = new THREE.MeshPhysicalMaterial({
      color: "#9fdcff", transparent: true, opacity: 0.12, roughness: 0.1,
      side: THREE.DoubleSide, depthWrite: false,
    });
    const shell = new THREE.MeshStandardMaterial({ color: "#2a3a42", metalness: 0.4, roughness: 0.5 });
    // Air path: nozzle (x=-6) → filter (x=-2) → fan (x=1.5) → exhaust (x=5)
    const path = [
      new THREE.Vector3(-6.5, -1.3, 0), new THREE.Vector3(-5.2, -0.6, 0),
      new THREE.Vector3(-4, 0, 0), new THREE.Vector3(5.5, 0, 0),
    ];
    const curve = new THREE.CatmullRomCurve3(path, false, "centripetal");
    const duct = new THREE.Mesh(new THREE.TubeGeometry(curve, 80, 0.62, 32, false), glass);
    g.add(duct);
    const nozzle = new THREE.Mesh(new THREE.CylinderGeometry(0.62, 1.1, 0.35, 32, 1, true), shell);
    nozzle.position.copy(path[0]).add(new THREE.Vector3(0, -0.1, 0));
    nozzle.rotation.z = -0.5;
    g.add(nozzle);

    const filterMat = new THREE.MeshStandardMaterial({ color: "#d9c38a", roughness: 0.9, transparent: true, opacity: 0.85 });
    const filter = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.6, 0.28, 32), filterMat);
    filter.rotation.z = Math.PI / 2;
    filter.position.set(-2, 0, 0);
    g.add(filter);
    // pleats
    for (let i = 0; i < 9; i += 1) {
      const pleat = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.04, 1.14), new THREE.MeshStandardMaterial({ color: "#a88f55" }));
      pleat.position.set(-2, -0.5 + i * 0.125, 0);
      g.add(pleat);
    }

    const fan = new THREE.Group();
    const bladeMat = new THREE.MeshStandardMaterial({ color: "#c7d6dd", metalness: 0.7, roughness: 0.25 });
    for (let i = 0; i < 7; i += 1) {
      const blade = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.52, 0.16), bladeMat);
      blade.position.y = 0.3;
      const arm = new THREE.Group();
      arm.rotation.x = (i / 7) * Math.PI * 2;
      blade.rotation.y = 0.5;
      arm.add(blade);
      fan.add(arm);
    }
    fan.add(new THREE.Mesh(new THREE.SphereGeometry(0.12, 16, 12), shell));
    fan.position.set(1.5, 0, 0);
    g.add(fan);
    const motor = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.3, 0.7, 24), shell);
    motor.rotation.z = Math.PI / 2;
    motor.position.set(2.2, 0, 0);
    g.add(motor);

    // leak / bypass: side inlet near the filter housing
    const leakPath = [new THREE.Vector3(-0.6, 2.1, 0.9), new THREE.Vector3(-0.4, 0.9, 0.4), new THREE.Vector3(0.2, 0.1, 0), new THREE.Vector3(1.2, 0, 0)];
    const leakStream = stream(leakPath, 160, 0.12);
    g.add(leakStream.object);
    const mainStream = stream(path, 900, 0.5);
    g.add(mainStream.object);

    // Battery pack + wires to blower motor
    const packMat = new THREE.MeshStandardMaterial({ color: "#4a6a80", roughness: 0.6, emissive: "#000000" });
    const pack = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.7, 1.2), packMat);
    pack.position.set(-1, -1.25, -3.4);
    g.add(pack);
    const socBar = new THREE.Mesh(new THREE.BoxGeometry(2, 0.12, 0.02), new THREE.MeshBasicMaterial({ color: "#78dec9" }));
    socBar.position.set(-1, -1.0, -2.79);
    g.add(socBar);
    const wireMat = new THREE.MeshStandardMaterial({ color: "#4a6a80", emissive: "#000000", roughness: 0.4 });
    const wireCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.1, -1.0, -3.4), new THREE.Vector3(1.2, -0.9, -2.4),
      new THREE.Vector3(2.2, -0.6, -0.9), new THREE.Vector3(2.2, -0.3, -0.2),
    ]);
    g.add(new THREE.Mesh(new THREE.TubeGeometry(wireCurve, 40, 0.045, 10, false), wireMat));
    // magnetic field rings around the wire midpoint
    const rings = new THREE.Group();
    const mid = wireCurve.getPointAt(0.45), tan = wireCurve.getTangentAt(0.45);
    for (let i = 0; i < 4; i += 1) {
      const ring = new THREE.Mesh(
        new THREE.TorusGeometry(0.15 + i * 0.12, 0.008, 6, 48),
        new THREE.MeshBasicMaterial({ color: "#ffd387", transparent: true, opacity: 0.7 - i * 0.14 }),
      );
      ring.position.copy(mid);
      ring.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), tan);
      rings.add(ring);
    }
    g.add(rings);

    const labels = {
      suction: label(""), fan: label(""), leak: label("", "#4fe3b5"),
      pack: label("", "#ffd387"), wire: label("", "#ffd387"),
    };
    labels.suction.position.set(-4.2, 1.2, 0);
    labels.fan.position.set(3.6, 1.1, 0);
    labels.leak.position.set(-0.6, 2.6, 0.9);
    labels.pack.position.set(-1, -0.35, -3.6);
    labels.wire.position.set(2.6, -1.3, -1.3);
    Object.values(labels).forEach((l) => g.add(l));

    let fanSpeed = 0;
    replace(g, [1.5, 3.4, 9.5], [0, -0.2, -0.4]);
    tick = (dt) => {
      fan.rotation.x += fanSpeed * dt;
      mainStream.step(dt);
      leakStream.step(dt);
      rings.children.forEach((r, i) => r.scale.setScalar(1 + 0.08 * Math.sin(clock.elapsedTime * 3 - i)));
    };

    return function update(report, sample, submitted) {
      const air = report.airflow[sample.phase_index];
      const maxFlow = Math.max(...report.airflow.map((a) => a.flow_m3_s), 1e-9);
      const maxP = Math.max(...report.airflow.map((a) => a.fan_pressure_pa), 1);
      const suctionT = air.suction_pa / maxP;
      // Pressure along duct: inlet ~ ambient, after filter = -suction-ish drop,
      // after fan = rise. Colour encodes static pressure relative to fan rise.
      mainStream.state.colorAt = (u) => (u < 0.33 ? ramp(0.35 - suctionT * 0.35 * (u / 0.33))
        : u < 0.62 ? ramp(0.05) : ramp(0.55 + 0.45 * Math.min(1, (u - 0.62) / 0.1)));
      mainStream.state.speed = 0.08 + 0.32 * air.flow_m3_s / maxFlow;
      leakStream.state.colorAt = () => LEAK;
      leakStream.state.speed = 0.08 + 0.6 * air.leak_flow_m3_s / maxFlow;
      leakStream.object.visible = air.leak_flow_m3_s > 0;
      fanSpeed = 6 + 30 * air.flow_m3_s / maxFlow;
      // filter darkens as restriction grows
      const losses = submitted?.phases?.map((p) => p.filter_loss ?? p.restriction ?? 0) ?? [];
      const restricted = /restrict/i.test(air.phase) || sample.phase_index > 0 && losses.length > 1;
      filterMat.color.set(restricted ? "#8a6d3b" : "#d9c38a");

      const blower = sample.dc.branches?.find((b) => b.name === submitted.blower.name);
      packMat.color.copy(heat(sample.pack_temperature_c));
      packMat.emissive.copy(heat(sample.pack_temperature_c)).multiplyScalar(0.25);
      socBar.scale.x = Math.max(0.02, sample.soc);
      socBar.position.x = -1 - (1 - sample.soc);
      const wireT = blower?.wire_temperature_c ?? 22;
      wireMat.color.copy(heat(wireT));
      wireMat.emissive.copy(heat(wireT)).multiplyScalar(0.5);
      const bField = blower?.isolated_dc_flux_density_t ?? 0;
      rings.visible = bField > 0;
      rings.children.forEach((r, i) => { r.material.opacity = Math.min(0.9, bField * 1e6 / 120) * (1 - i * 0.2); });

      labels.suction.set(`Suction ${Math.round(air.suction_pa)} Pa · ${(air.useful_inlet_flow_m3_s * 1000).toFixed(1)} L/s`);
      labels.fan.set(`Fan +${Math.round(air.fan_pressure_pa)} Pa · ${(air.flow_m3_s * 1000).toFixed(1)} L/s`);
      labels.leak.set(`Leak ${(air.leak_flow_m3_s * 1000).toFixed(1)} L/s`);
      labels.pack.set(`Pack ${sample.pack_temperature_c.toFixed(1)} °C · ${(sample.soc * 100).toFixed(0)} %`);
      labels.wire.set(blower ? `Wire ${wireT.toFixed(1)} °C · ${(bField * 1e6).toFixed(0)} µT` : "No DC solution");
      mainStream.place();
      leakStream.place();
    };
  }

  // ----------------------------------------------------------------- rotor
  function buildRotor(report, submitted) {
    const g = new THREE.Group();
    const n = Math.max(1, Math.min(submitted.rotor_count, 12));
    const R = 0.75;                        // display rotor radius
    const arm = n === 1 ? 0 : R * 2.3 / (2 * Math.sin(Math.PI / n));
    const body = new THREE.MeshStandardMaterial({ color: "#2f3f47", metalness: 0.5, roughness: 0.4 });
    const hub = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.7, 0.35, 24), body);
    hub.position.y = 1.5;
    g.add(hub);
    const props = [];
    const streams = [];
    const wakeRatio = Math.sqrt(report.induced_velocity_m_s / Math.max(report.far_wake_velocity_m_s, 1e-9)); // ≈ 1/√2
    const vmax = Math.max(report.far_wake_velocity_m_s, 1e-6);
    for (let i = 0; i < n; i += 1) {
      const a = (i / n) * Math.PI * 2 + Math.PI / n;
      const x = Math.cos(a) * arm, z = Math.sin(a) * arm;
      if (arm) {
        const beam = new THREE.Mesh(new THREE.BoxGeometry(arm, 0.08, 0.12), body);
        beam.position.set(x / 2, 1.5, z / 2);
        beam.rotation.y = -a;
        g.add(beam);
      }
      const disk = new THREE.Mesh(
        new THREE.CircleGeometry(R, 48),
        new THREE.MeshBasicMaterial({ color: "#3fc8ff", transparent: true, opacity: 0.16, side: THREE.DoubleSide, depthWrite: false }),
      );
      disk.rotation.x = -Math.PI / 2;
      disk.position.set(x, 1.62, z);
      g.add(disk);
      const prop = new THREE.Group();
      for (let b = 0; b < 2; b += 1) {
        const blade = new THREE.Mesh(new THREE.BoxGeometry(R * 1.9, 0.02, 0.09), new THREE.MeshStandardMaterial({ color: "#dfe8ec", metalness: 0.4 }));
        blade.rotation.y = b * Math.PI / 2 * 2;
        prop.add(blade);
      }
      prop.position.set(x, 1.64, z);
      g.add(prop);
      props.push(prop);
      // Streamtube: contracts from R at the disk to R·wakeRatio far below.
      const tube = new THREE.Mesh(
        new THREE.CylinderGeometry(R, R * wakeRatio, 3.0, 40, 1, true),
        new THREE.MeshBasicMaterial({ color: "#8b7dff", transparent: true, opacity: 0.08, side: THREE.DoubleSide, depthWrite: false }),
      );
      tube.position.set(x, 0.1, z);
      g.add(tube);
      const s = stream([
        new THREE.Vector3(x, 3.0, z), new THREE.Vector3(x, 1.62, z),
        new THREE.Vector3(x, 0.4, z), new THREE.Vector3(x, -1.4, z),
      ], 260, R * 0.95);
      // above disk the inflow tube is wider; below it contracts
      s.seeds.forEach((seed) => {
        seed.radiusScale = (u) => (u < 0.4 ? 1.35 - 0.35 * (u / 0.4) : 1 - (1 - wakeRatio) * Math.min(1, (u - 0.4) / 0.35));
      });
      // speed: ~0 far above, v_i at disk, 2 v_i in the far wake
      const vAt = (u) => (u < 0.4 ? 0.15 + 0.85 * (u / 0.4) * report.induced_velocity_m_s / vmax * 2
        : (report.induced_velocity_m_s + (report.far_wake_velocity_m_s - report.induced_velocity_m_s) * Math.min(1, (u - 0.4) / 0.35)) / vmax);
      s.state.speedAt = (u) => 0.3 + vAt(u);
      s.state.colorAt = (u) => ramp(vAt(u) * 0.95);
      s.state.speed = 0.18 + 0.02 * Math.min(vmax, 20);
      s.place();
      g.add(s.object);
      streams.push(s);
    }
    const tag = label(`Induced ${report.induced_velocity_m_s.toFixed(1)} m/s → wake ${report.far_wake_velocity_m_s.toFixed(1)} m/s`);
    tag.position.set(0, 3.4, 0);
    tag.scale.set(3.6, 0.6, 1);
    g.add(tag);
    const thrust = label(`Thrust need ${report.thrust_required_n.toFixed(1)} N · ${Math.round(report.shaft_power_required_w)} W`,
      report.thrust_available_n != null && report.thrust_available_n < report.thrust_required_n ? "#ffd387" : "#c9f3ff");
    thrust.position.set(0, -1.9, 0);
    thrust.scale.set(3.6, 0.6, 1);
    g.add(thrust);
    const span = Math.max(arm + R, 2);
    const realRadius = (submitted.diameter_m ?? 0.1) / 2;
    replace(g, [span * 2.6, span * 2.0 + 2.5, span * 3.4], [0, 0.4, 0], realRadius / R);
    tick = (dt) => {
      props.forEach((p, i) => { p.rotation.y += (i % 2 ? -1 : 1) * 40 * dt; });
      streams.forEach((s) => s.step(dt));
    };
  }

  return {
    dispose() {
      renderer.setAnimationLoop(null);
      renderer.dispose();
      renderer.domElement.remove();
    },
    vacuum(report, submitted) { this.updateSample = buildVacuum(); this.submitted = submitted; },
    sample(report, sample) { this.updateSample?.(report, sample, this.submitted); },
    rotor(report, submitted) { this.updateSample = null; buildRotor(report, submitted); },
  };
}
