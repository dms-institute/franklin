// Classical solver results drawn inside Franklin Studio's main viewport.
// The CAD viewport keeps its own camera controls; this overlay follows it.
import { createScene } from "/static/classical/scene3d.mjs?v=9";

let open = null;

function el(tag, attrs = {}, text) {
  const node = Object.assign(document.createElement(tag), attrs);
  if (text !== undefined) node.textContent = text;
  return node;
}
const fmt = (v, u, d = 1) => (Number.isFinite(v) ? `${v.toFixed(d)} ${u}` : "—");

async function solve(mode) {
  const inputs = await (await fetch(`/static/classical/${mode}.json`)).json();
  const response = await fetch(`/api/classical/${mode}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(inputs),
  });
  if (!response.ok) throw new Error(`${mode} solver returned ${response.status}`);
  return { inputs, report: await response.json() };
}

export function openClassicalOverlay(main) {
  if (open) return open;
  const vp = window.franklinViewport;
  if (!vp) throw new Error("Studio viewport handle missing");
  const gridWas = vp.showGrid;
  vp.setGrid(false);

  const layer = el("div", { className: "classical-layer" });
  Object.assign(layer.style, { position: "absolute", inset: "0", pointerEvents: "none", zIndex: "5" });
  const canvasBox = vp.canvas.getBoundingClientRect(), mainBox = main.getBoundingClientRect();
  layer.style.inset = `${canvasBox.top - mainBox.top}px auto auto ${canvasBox.left - mainBox.left}px`;
  main.append(layer);
  const view = createScene(layer, { viewport: vp });
  view_style(layer);

  const panel = el("div", { className: "classical-panel" });
  Object.assign(panel.style, {
    position: "absolute", top: "12px", right: "12px", zIndex: "8", width: "270px",
    padding: "10px 12px", borderRadius: "8px", font: "12px system-ui, sans-serif",
    background: "rgba(16,22,26,.9)", color: "#edf3f4", border: "1px solid #3fc8ff55",
  });
  const head = el("div");
  Object.assign(head.style, { display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" });
  const title = el("strong", {}, "Classical solvers");
  const close = el("button", { type: "button", title: "Close" }, "×");
  Object.assign(close.style, { background: "none", border: "0", color: "#adbec3", fontSize: "16px", cursor: "pointer" });
  head.append(title, close);
  const pick = el("select");
  pick.append(el("option", { value: "vacuum" }, "Vacuum rover"), el("option", { value: "rotor" }, "Drone hover"));
  Object.assign(pick.style, { width: "100%", marginBottom: "8px" });
  const slider = el("input", { type: "range", min: 0, value: 0, step: 1 });
  slider.style.width = "100%";
  const info = el("div");
  info.style.cssText = "display:grid;gap:3px;color:#adbec3;margin-top:6px";
  const foot = el("div", {}, "Schematic geometry · solver-driven colors · synthetic example inputs");
  foot.style.cssText = "margin-top:8px;color:#7d8f95;font-size:11px";
  const full = el("a", { href: "/classical" }, "Open full workbench →");
  full.style.cssText = "display:block;margin-top:4px;color:#78dec9;font-size:11px";
  panel.append(head, pick, slider, info, foot, full);
  main.append(panel);

  let current = null;
  function showSample() {
    const { report, inputs } = current;
    const sample = report.trace[Number(slider.value)];
    const air = report.airflow[sample.phase_index];
    view.sample(report, sample);
    const blower = sample.dc.branches?.find((b) => b.name === inputs.blower.name);
    info.replaceChildren(...[
      `${fmt(sample.time_s, "s", 0)} · ${air.phase}`,
      `Airflow ${fmt(air.flow_m3_s * 1000, "L/s")} · suction ${fmt(air.suction_pa, "Pa", 0)}`,
      `Pack ${fmt(sample.dc.terminal_voltage_v, "V", 2)} · ${fmt(sample.pack_temperature_c, "°C")} · ${fmt(sample.soc * 100, "%", 0)}`,
      `Blower wire ${fmt(blower?.wire_temperature_c, "°C")} · ${fmt((blower?.isolated_dc_flux_density_t ?? NaN) * 1e6, "µT", 0)}`,
    ].map((t) => el("div", {}, t)));
  }
  async function load(mode) {
    info.replaceChildren(el("div", {}, "Solving…"));
    try {
      current = await solve(mode);
    } catch (error) {
      info.replaceChildren(el("div", {}, String(error.message || error)));
      return;
    }
    const { report, inputs } = current;
    if (mode === "vacuum") {
      slider.hidden = false;
      slider.max = report.trace.length - 1;
      slider.value = report.trace.length - 1;
      view.vacuum(report, inputs);
      showSample();
    } else {
      slider.hidden = true;
      view.rotor(report, inputs);
      info.replaceChildren(...[
        `Thrust need ${fmt(report.thrust_required_n, "N", 2)} · available ${fmt(report.thrust_available_n, "N", 2)}`,
        `Induced ${fmt(report.induced_velocity_m_s, "m/s")} → wake ${fmt(report.far_wake_velocity_m_s, "m/s")}`,
        `Disk airflow ${fmt(report.volume_flow_m3_s * 1000, "L/s")} · shaft ${fmt(report.shaft_power_required_w, "W")}`,
      ].map((t) => el("div", {}, t)));
    }
  }
  slider.addEventListener("input", showSample);
  pick.addEventListener("change", () => load(pick.value));
  close.addEventListener("click", () => {
    view.dispose();
    layer.remove();
    panel.remove();
    vp.setGrid(gridWas);
    open = null;
  });
  load("vacuum");
  open = { close: () => close.click() };
  return open;
}
function view_style(layer) {
  const canvas = layer.querySelector("canvas");
  if (canvas) canvas.style.pointerEvents = "none";
}
