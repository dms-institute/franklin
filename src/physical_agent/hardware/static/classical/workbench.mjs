import { createScene } from "/static/classical/scene3d.mjs?v=9";
const $ = (id) => document.getElementById(id);
const colors = ["#78dec9", "#ffd387", "#97bfff", "#d8adff"];
const fluidColors = ["#3fc8ff", "#4fe3b5", "#8b7dff", "#ff8fb1"];
const reasons = {
  schedule_complete: "Schedule complete",
  capacity_exhausted: "Battery capacity exhausted",
  pack_voltage_cutoff: "Battery voltage cutoff",
  load_undervoltage: "Load voltage cutoff",
  no_dc_equilibrium: "No DC operating point",
};
const scenario = $("scenario");
const controls = $("controls");
let report;
let submitted;
let plots = [];
let sequence = 0;
let defaults;
let fields = [];
let view3d = null;
function scene3d() {
  try { view3d ??= createScene($("scene3d")); } catch (error) { $("scene3d").textContent = "3D view unavailable (WebGL)"; }
  return view3d;
}

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}
function number(value, units = "", digits = 2) {
  return Number.isFinite(value)
    ? `${value.toLocaleString(undefined, { maximumFractionDigits: digits })}${units ? " " + units : ""}`
    : "—";
}
function status(message, error = false) {
  $("status").textContent = message;
  $("status").classList.toggle("error", error);
}
function addInput(target, key, label, options = {}) {
  const wrap = element("label", label);
  const input = element("input");
  input.type = "number";
  input.step = options.step ?? "any";
  input.min = options.min ?? 0;
  if (options.max !== undefined) input.max = options.max;
  input.required = !options.optional;
  input.value = target[key] ?? "";
  wrap.append(input);
  controls.append(wrap);
  fields.push({ input, target, key });
  input.addEventListener("input", () => {
    for (const field of fields) {
      field.target[field.key] = field.input.value === "" ? null : field.input.valueAsNumber;
    }
    scenario.value = JSON.stringify(defaults, null, 2);
  });
}
function applyInputs(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("Enter a JSON scenario object.");
  }
  controls.replaceChildren();
  fields = [];
  defaults = value;
  if ($("mode").value === "vacuum") {
    addInput(value, "initial_soc", "Starting state of charge (0–1)", { max: 1 });
    addInput(value, "ambient_temperature_c", "Ambient temperature (°C)", { min: -273.15 });
    if (value.blower?.wire) {
      addInput(value.blower.wire, "loop_length_m", "Blower wire loop length (m)", { min: 0.001 });
      addInput(value.blower.wire, "magnetic_probe_distance_m", "Blower field probe distance (m)", {
        min: 0.0001, optional: true,
      });
    }
    if (Array.isArray(value.phases)) {
      for (const phase of value.phases.slice(0, 4)) {
        if (!phase?.air_path) continue;
        addInput(phase, "duration_s", `${phase.name} (s)`, { min: 0.001 });
        addInput(phase.air_path, "filter_loss_pa_s2_per_m6", `${phase.name} loss (Pa·s²/m⁶)`);
      }
    }
  } else {
    addInput(value, "mass_kg", "Takeoff mass (kg)", { min: 0.001 });
    addInput(value, "rotor_count", "Rotor count", { min: 1, step: 1 });
    addInput(value, "diameter_m", "Rotor diameter (m)", { min: 0.001 });
    addInput(value, "air_density_kg_m3", "Air density (kg/m³)", { min: 0.001 });
    addInput(value, "figure_of_merit", "Hover figure of merit (0–1)", { min: 0.001, max: 1 });
    addInput(value, "shaft_power_available_each_w", "Available shaft power per rotor (W)", { optional: true });
  }
  scenario.value = JSON.stringify(value, null, 2);
}
function metric(label, value, color) {
  const box = element("div", undefined, "metric");
  box.style.setProperty("--tone", color);
  box.append(element("span", label), element("strong", value));
  return box;
}
function flowRow(items, kind) {
  const row = element("div", undefined, kind ? `flow-row ${kind}` : "flow-row");
  items.forEach(([label, value], index) => {
    if (index) {
      const arrow = element("span", "→", "arrow");
      arrow.setAttribute("aria-hidden", "true");
      row.append(arrow);
    }
    const box = element("div", undefined, "node");
    box.append(element("span", label), element("strong", value));
    row.append(box);
  });
  return row;
}
function addTable(labels, rows) {
  const scroller = element("div", undefined, "scroll");
  const table = element("table");
  const top = table.createTHead().insertRow();
  labels.forEach((label) => {
    const cell = element("th", label);
    cell.scope = "col";
    top.append(cell);
  });
  const body = table.createTBody();
  rows.forEach((row) => {
    const tr = body.insertRow();
    row.forEach((value) => { tr.insertCell().textContent = value; });
  });
  scroller.append(table);
  $("details").append(scroller);
}
function drawPlot({ canvas, series, low, high, unit, palette, fill }, sample) {
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const left = 47, right = width - 12, top = 12, bottom = height - 22;
  const total = report.elapsed_s || 1;
  const x = (i) => left + (right - left) * report.trace[i].time_s / total;
  const y = (value) => bottom - (bottom - top) * (value - low) / (high - low);
  ctx.font = "11px system-ui";
  ctx.fillStyle = "#adbec3";
  ctx.textAlign = "right";
  for (let i = 0; i <= 3; i += 1) {
    const value = low + (high - low) * i / 3;
    const line = y(value);
    ctx.fillText(number(value, "", 2), left - 5, line + 4);
    ctx.beginPath();
    ctx.strokeStyle = "#34444b";
    ctx.moveTo(left, line);
    ctx.lineTo(right, line);
    ctx.stroke();
  }
  ctx.textAlign = "left";
  ctx.fillText(unit, 1, height - 4);
  ctx.fillText("0 s", left, height - 4);
  ctx.textAlign = "right";
  ctx.fillText(number(report.elapsed_s, "s"), right, height - 4);
  for (const [j, { values }] of series.entries()) {
    const tone = palette[j % palette.length];
    if (fill) {
      const gradient = ctx.createLinearGradient(0, top, 0, bottom);
      gradient.addColorStop(0, tone + "66");
      gradient.addColorStop(1, tone + "05");
      ctx.fillStyle = gradient;
      ctx.beginPath();
      let start = null, last = null;
      values.forEach((value, i) => {
        if (!Number.isFinite(value)) return;
        if (start === null) { start = i; ctx.moveTo(x(i), bottom); }
        ctx.lineTo(x(i), y(value));
        last = i;
      });
      if (start !== null) { ctx.lineTo(x(last), bottom); ctx.closePath(); ctx.fill(); }
    }
    ctx.strokeStyle = tone;
    ctx.fillStyle = tone;
    ctx.lineWidth = fill ? 2 : 1.7;
    ctx.beginPath();
    let connected = false;
    values.forEach((value, i) => {
      if (!Number.isFinite(value)) { connected = false; return; }
      if (connected) ctx.lineTo(x(i), y(value));
      else ctx.moveTo(x(i), y(value));
      connected = true;
    });
    ctx.stroke();
    if (Number.isFinite(values[sample])) {
      ctx.beginPath();
      ctx.arc(x(sample), y(values[sample]), 3, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.beginPath();
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#edf3f4";
  ctx.setLineDash([3, 4]);
  ctx.moveTo(x(sample), top);
  ctx.lineTo(x(sample), bottom);
  ctx.stroke();
}
function createPlot(title, unit, definitions, { fluid = false } = {}) {
  const palette = fluid ? fluidColors : colors;
  const series = definitions.map(([name, read]) => ({
    name, values: report.trace.map((sample) => read(sample, report.airflow[sample.phase_index])),
  })).filter(({ values }) => values.some(Number.isFinite));
  if (!series.length) return;
  const collection = series.flatMap(({ values }) => values.filter(Number.isFinite));
  const low = Math.min(...collection);
  const high = Math.max(...collection);
  const padding = (high - low || Math.max(Math.abs(high) * 0.05, 0.1)) * 0.12;
  const card = element("section", undefined, fluid ? "panel plot fluid" : "panel plot");
  const canvas = element("canvas");
  canvas.setAttribute("aria-hidden", "true");
  const legend = element("div", undefined, "legend");
  series.forEach(({ name }, index) => {
    const key = element("span", name);
    key.style.setProperty("--tone", palette[index % palette.length]);
    legend.append(key);
  });
  card.append(element("h2", title), canvas, legend);
  $("charts").append(card);
  plots.push({ canvas, series, low: low - padding, high: high + padding, unit, palette, fill: fluid });
}
function branchAt(sample, name) {
  return sample.dc.branches?.find((branch) => branch.name === name);
}
function renderSample() {
  const index = Number($("cursor").value);
  const sample = report.trace[index];
  const air = report.airflow[sample.phase_index];
  const { dc } = sample;
  const blower = branchAt(sample, submitted.blower.name);
  $("sample").textContent = `${number(sample.time_s, "s")} · ${air.phase}`;
  $("metrics").replaceChildren(
    metric("Airflow", number(air.flow_m3_s * 1000, "L/s"), fluidColors[0]),
    metric("Blower input", number(air.fan_input_power_w, "W"), colors[1]),
    metric("Pack terminal", number(dc.terminal_voltage_v, "V"), colors[2]),
    metric("Pack temperature", number(sample.pack_temperature_c, "°C"), colors[3]),
    metric("State of charge", number(sample.soc * 100, "%"), colors[0]),
  );
  $("diagram").replaceChildren(
    flowRow([
      ["Inlet + bypass", `${number(air.useful_inlet_flow_m3_s * 1000, "L/s")} + ${number(air.leak_flow_m3_s * 1000, "L/s")}`],
      ["Inlet suction", number(air.suction_pa, "Pa")],
      ["Fan pressure rise", number(air.fan_pressure_pa, "Pa")],
    ], "fluid"),
    flowRow([
      ["Open-circuit battery", number(dc.open_circuit_v, "V")],
      ["Pack terminal", number(dc.terminal_voltage_v, "V")],
      ["Blower terminal", number(blower?.load_voltage_v, "V")],
    ], "electric"),
  );
  const details = $("details");
  details.replaceChildren(element("h2", "DC harness at selected sample"));
  if (dc.branches) {
    addTable(["Branch", "Current", "Load voltage", "Drop", "Wire heat", "Wire temp.", "Probe field"], dc.branches.map(
      (b) => [
        b.name, number(b.current_a, "A"), number(b.load_voltage_v, "V"),
        number(b.voltage_drop_v, "V", 3), number(b.heat_w, "W", 3),
        number(b.wire_temperature_c, "°C"),
        b.isolated_dc_flux_density_t == null ? "—" :
          `${number(b.isolated_dc_flux_density_t * 1e6, "µT")} at ${number(b.magnetic_probe_distance_m * 1000, "mm")}`,
      ],
    ));
  } else {
    details.append(element("p", "No branch solution at this operating point.", "warning"));
  }
  details.append(element("p", "Field probes estimate an isolated straight conductor. Harness return paths can cancel part of the field."));
  details.append(element("p", `Input sources · ${air.source.fan} · ${air.source.air_path} · ${report.battery_source}`));
  scene3d()?.sample(report, sample);
  plots.forEach((plot) => drawPlot(plot, index));
}
function renderVacuum() {
  const reason = reasons[report.stop_reason] ?? report.stop_reason;
  $("outcome").textContent = `${reason} · ${number(report.elapsed_s, "s")}`;
  $("outcome").classList.toggle("warning", report.stop_reason !== "schedule_complete");
  $("visual-title").textContent = "Airflow and power path";
  $("timeline").hidden = false;
  $("cursor").max = report.trace.length - 1;
  $("cursor").value = report.trace.length - 1;
  scene3d()?.vacuum(report, submitted);
  const wire = (sample) => branchAt(sample, submitted.blower.name);
  createPlot("Airflow", "L/s", [
    ["Total", (_, air) => air.flow_m3_s * 1000],
    ["Useful", (_, air) => air.useful_inlet_flow_m3_s * 1000],
    ["Leak", (_, air) => air.leak_flow_m3_s * 1000],
  ], { fluid: true });
  createPlot("DC voltage", "V", [
    ["Open circuit", (s) => s.dc.open_circuit_v],
    ["Pack terminal", (s) => s.dc.terminal_voltage_v],
    ["Blower terminal", (s) => wire(s)?.load_voltage_v],
  ]);
  createPlot("Temperature", "°C", [
    ["Battery", (s) => s.pack_temperature_c],
    ["Blower wire", (s) => wire(s)?.wire_temperature_c],
  ]);
  createPlot("Blower wire probe", "µT", [
    ["Isolated DC field", (s) => wire(s)?.isolated_dc_flux_density_t == null
      ? null : wire(s).isolated_dc_flux_density_t * 1e6],
  ]);
  createPlot("Pack charge", "%", [
    ["State of charge", (s) => s.soc * 100],
  ]);
  createPlot("Blower power and heat", "W", [
    ["Blower electrical input", (_, air) => air.fan_input_power_w],
    ["Pack resistive heat", (s) => s.dc.pack_heat_w],
    ["Blower wire heat", (s) => wire(s)?.heat_w],
  ]);
  renderSample();
}
function renderRotor() {
  const insufficientThrust = report.thrust_available_n !== null
    && report.thrust_available_n < report.thrust_required_n;
  $("outcome").textContent = insufficientThrust ? "Available thrust is below the hover requirement" : "Stationary hover estimate";
  $("outcome").classList.toggle("warning", insufficientThrust);
  $("visual-title").textContent = "Rotor disk airflow";
  $("timeline").hidden = true;
  scene3d()?.rotor(report, submitted);
  $("metrics").replaceChildren(
    metric("Required thrust", number(report.thrust_required_n, "N"), colors[0]),
    metric("Available static thrust", number(report.thrust_available_n, "N"), colors[1]),
    metric("Disk airflow", number(report.volume_flow_m3_s * 1000, "L/s"), fluidColors[0]),
    metric("Hover shaft power", number(report.shaft_power_required_w, "W"), colors[3]),
  );
  const rotors = element("div", undefined, "rotors");
  rotors.setAttribute("aria-hidden", "true");
  for (let i = 0; i < Math.min(submitted.rotor_count, 24); i += 1) {
    rotors.append(element("span", "↓", "rotor"));
  }
  $("diagram").replaceChildren(flowRow([
    ["Rotor disks", number(submitted.rotor_count)],
    ["Induced speed at disk", number(report.induced_velocity_m_s, "m/s")],
    ["Far wake speed", number(report.far_wake_velocity_m_s, "m/s")],
    ["Disk loading", number(report.disk_loading_pa, "Pa")],
  ], "fluid"));
  const details = $("details");
  details.replaceChildren(element("h2", "Thrust and power"));
  if (Number.isFinite(report.thrust_available_n)) {
    const scale = Math.max(report.thrust_required_n, report.thrust_available_n);
    for (const [label, thrust] of [
      ["Hover requirement", report.thrust_required_n], ["Available static thrust", report.thrust_available_n],
    ]) {
      const bar = element("div", undefined, "bar");
      const fill = element("div");
      fill.style.width = `${100 * thrust / scale}%`;
      bar.append(fill);
      details.append(element("p", `${label} · ${number(thrust, "N")}`), bar);
    }
  }
  details.append(element("p", `Per rotor · ${number(report.thrust_required_each_n, "N")} required · ${number(report.disk_area_each_m2, "m²", 4)} disk area`));
  details.append(element("p", "The hover model assumes equal rotor loading and free air. Shaft power excludes motor and controller losses."));
  details.append(element("p", `Input source · ${report.source}`));
}
async function run() {
  const token = ++sequence;
  const mode = $("mode").value;
  $("run").disabled = true;
  $("results").hidden = true;
  status("Computing operating points…");
  try {
    const input = JSON.parse(scenario.value);
    const response = await fetch(`/api/classical/${mode}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(input),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error ?? "The simulation failed.");
    if (token !== sequence) return;
    applyInputs(input);
    report = data;
    submitted = input;
    plots = [];
    $("charts").replaceChildren();
    $("results").hidden = false;
    if (mode === "vacuum") renderVacuum();
    else renderRotor();
    status("Run complete");
  } catch (error) {
    if (token === sequence) {
      $("results").hidden = true;
      status(error.message, true);
    }
  } finally {
    if (token === sequence) $("run").disabled = false;
  }
}
async function loadExample() {
  const token = ++sequence;
  $("results").hidden = true;
  $("run").disabled = true;
  $("reset").disabled = true;
  status("Loading example…");
  try {
    const response = await fetch(`/static/classical/${$("mode").value}.json`);
    if (!response.ok) throw new Error("Could not load the example.");
    const example = await response.json();
    if (token !== sequence) return;
    applyInputs(example);
    $("reset").disabled = false;
    await run();
  } catch (error) {
    if (token === sequence) status(error.message, true);
  }
}
$("mode").addEventListener("change", loadExample);
$("reset").addEventListener("click", loadExample);
$("apply").addEventListener("click", () => {
  try { applyInputs(JSON.parse(scenario.value)); status("Inputs updated"); }
  catch (error) { status(error.message, true); }
});
$("solver").addEventListener("submit", (event) => { event.preventDefault(); run(); });
$("cursor").addEventListener("input", renderSample);
new ResizeObserver(() => {
  if (!$("results").hidden) plots.forEach((plot) => drawPlot(plot, Number($("cursor").value)));
}).observe($("results"));
loadExample();
