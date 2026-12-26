import {mountPhoto} from "./photo.mjs?v=1";

const controls = {
  vacuum: {label: "Starting battery charge (0–1)", min: 0, max: 1, step: .05, initial: .85},
  rotor: {label: "Takeoff mass (kg)", min: .01, max: 100, step: .01, initial: .25},
  cell: {label: "Growth-rate sample", min: 0, max: 7, step: 1, initial: 3},
};

function formatLength(metres) {
  const units = [[1, "m"], [.01, "cm"], [.001, "mm"], [1e-6, "µm"], [1e-9, "nm"], [1e-12, "pm"]];
  const [factor, unit] = units.find(([factor]) => metres >= factor * .999999) ?? units.at(-1);
  return `${Number((metres / factor).toPrecision(3))} ${unit}`;
}

async function request(params = {}, path = "/api/everything") {
  const response = await fetch(path + "?" + new URLSearchParams(params));
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? "Could not load the simulation.");
  return data;
}

function drawChart(canvas, chart) {
  const width = canvas.clientWidth;
  if (!width) return;
  const height = 150;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const context = canvas.getContext("2d");
  context.scale(dpr, dpr);
  const left = 51, right = width - 15, top = 12, bottom = height - 39;
  const {x, y, other} = chart;
  const x0 = Math.min(...x), x1 = Math.max(...x);
  const y0 = Math.min(...y, ...(other ?? [])), y1 = Math.max(...y, ...(other ?? []));
  const px = (value) => left + (value - x0) / (x1 - x0 || 1) * (right - left);
  const py = (value) => bottom - (value - y0) / (y1 - y0 || 1) * (bottom - top);
  context.font = "10px system-ui";
  context.fillStyle = "#B9CBDD";
  context.strokeStyle = "#526277";
  context.beginPath();
  context.moveTo(left, top);
  context.lineTo(left, bottom);
  context.lineTo(right, bottom);
  context.stroke();
  const label = (value) => String(Number(value.toPrecision(3)));
  context.textAlign = "right";
  context.fillText(label(y0), left - 5, bottom);
  if (y0 !== y1) context.fillText(label(y1), left - 5, top + 4);
  context.textAlign = "left";
  context.fillText(label(x0), left, bottom + 13);
  context.textAlign = "right";
  if (x0 !== x1) context.fillText(label(x1), right, bottom + 13);
  context.textAlign = "center";
  context.fillText(chart.x_label, (right + left) / 2, height - 5);
  context.save();
  context.translate(11, (top + bottom) / 2);
  context.rotate(-Math.PI / 2);
  context.fillText(chart.y_label, 0, 0);
  context.restore();

  for (const [values, color] of [[y, "#55D8BE"], [other, "#F9BA69"]]) {
    if (!values) continue;
    context.strokeStyle = color;
    context.lineWidth = 1.8;
    context.beginPath();
    x.forEach((value, i) => {
      if (i === 0) context.moveTo(px(value), py(values[i]));
      else context.lineTo(px(value), py(values[i]));
    });
    context.stroke();
  }
  const index = chart.selected_index ?? (x.length === 1 ? 0 : undefined);
  if (index !== undefined) {
    context.fillStyle = "#F9BA69";
    context.beginPath();
    context.arc(px(x[index]), py(y[index]), 4, 0, Math.PI * 2);
    context.fill();
  }
}

function chartView(chart) {
  const view = document.createElement("section");
  const heading = document.createElement("h3");
  heading.textContent = chart.title;
  view.append(heading);
  if (chart.bars) {
    const max = Math.max(...chart.bars.map(([, value]) => value), 1e-12);
    for (const [label, value] of chart.bars) {
      if (!Number.isFinite(value)) continue;
      const row = document.createElement("label");
      row.textContent = `${label} · ${Number(value.toPrecision(3))}`;
      const bar = document.createElement("meter");
      bar.max = max;
      bar.value = value;
      row.append(bar);
      view.append(row);
    }
    return {view, draw() {}};
  }
  const canvas = document.createElement("canvas");
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", `${chart.y_label} by ${chart.x_label}`);
  view.append(canvas);
  if (chart.other) {
    const key = document.createElement("small");
    key.textContent = "Teal · spatial solve   Amber · one-mode model";
    view.append(key);
  }
  return {view, draw: () => drawChart(canvas, chart)};
}

export const MODULES = {
  everything: "Everything",
  classical: "Classical",
  bio: "Bio",
  nano: "Nano",
  neuro: "Neuro",
  interface: "Interface",
};

export function normalizeModule(value) {
  const key = String(value ?? "").toLowerCase();
  return key in MODULES ? key : "everything";
}

export function mountEverything(viewport, showScene, options = {}) {
  let module = normalizeModule(options.module);
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = "/static/everything/viewer.css?v=2";
  document.head.append(css);
  const panel = document.createElement("section");
  panel.className = "everything-controls";
  panel.setAttribute("aria-label", "Everything simulator");
  panel.hidden = true;
  panel.innerHTML = `
    <header><strong data-title>Everything simulator</strong>
      <select data-module aria-label="Franklin module">${Object.entries(MODULES)
        .map(([key, label]) => `<option value="${key}">${label}</option>`).join("")}</select>
      <button type="button" data-close>Close</button></header>
    <p data-ai-hint>Ask AI Coder to run anything across the Franklins; its results appear here.</p>
    <ol data-steps hidden aria-label="Cross-Franklin steps"></ol>
    <div>
      <label for="everythingScale">Physical scale</label><output data-scale-label></output>
      <input id="everythingScale" type="range" data-scale min="-10" max="-1" value="-1" step="1">
    </div>
    <div class="everything-endpoints" aria-hidden="true"><span>Molecular</span><span>Machine</span></div>
    <label>Model <select data-model></select></label>
    <form hidden>
      <label><span data-parameter-label></span> <input data-parameter type="number" required></label>
      <button type="submit">Run</button>
    </form>
    <p data-status role="status"></p>`;
  const chartPanel = document.createElement("section");
  chartPanel.className = "everything-charts";
  chartPanel.setAttribute("aria-label", "Simulation results");
  chartPanel.hidden = true;
  viewport.append(panel, chartPanel);
  let photo;
  const el = (selector) => panel.querySelector(selector);
  const slider = el("[data-scale]");
  const model = el("[data-model]");
  const parameter = el("[data-parameter]");
  const form = el("form");
  let shownSeq = null;
  const stepList = el("[data-steps]");
  const status = el("[data-status]");
  const moduleSelect = el("[data-module]");
  const title = el("[data-title]");
  const scaleBlock = slider.parentElement;
  const endpoints = el(".everything-endpoints");
  const modelLabel = model.parentElement;
  let catalog;
  let sequence = 0;
  let charts = [];
  const observer = new ResizeObserver(() => charts.forEach((chart) => chart.draw()));
  observer.observe(chartPanel);

  function close() {
    if (panel.hidden) return false;
    sequence++;
    panel.hidden = true;
    chartPanel.hidden = true;
    viewport.classList.remove("everything-open", "everything-plot-only");
    photo?.show(null);
    showScene(null);
    return true;
  }

  async function load(userValue) {
    const key = model.value;
    const token = ++sequence;
    chartPanel.hidden = true;
    status.textContent = "Loading model…";
    try {
      const params = userValue === undefined ? {model: key} : {model: key, value: userValue};
      const data = await request(params);
      if (token !== sequence) return;
      render(data, model.selectedOptions[0].text);
      status.textContent = `${formatLength(data.extent_m)} model extent · ${data.note}`;
    } catch (error) {
      if (token === sequence) status.textContent = error.message;
    }
  }

  function render(data, title) {
    if (photo === undefined) photo = mountPhoto(viewport);
    const pictured = Boolean(photo && data.photo);
    viewport.classList.toggle("everything-plot-only", data.scene.empty && !pictured);
    showScene(data.scene);
    photo?.show(data.photo, title);
    charts = data.charts.map(chartView);
    chartPanel.replaceChildren(...charts.map((chart) => chart.view));
    chartPanel.hidden = charts.length === 0;
    charts.forEach((chart) => chart.draw());
  }

  async function pollLatest() {
    if (panel.hidden) return;
    try {
      const head = await request(module === "everything" ? {} : {module}, "/api/everything/latest");
      if (!head.seq || head.seq === shownSeq) return;
      if (shownSeq === null && !head.fresh) { shownSeq = head.seq; return; }
      shownSeq = head.seq;
      if (!head.result) return;  // the latest run is outside this module
      showResult(head.result);
    } catch { /* AI Coder has not run anything yet */ }
  }

  function showResult(data) {
    sequence++;
    try {
      render(data, data.title);
      stepList.replaceChildren(...data.steps.map((step) => {
        const item = document.createElement("li");
        item.dataset.ok = String(step.ok);
        const mark = step.ok === true ? "✓" : step.ok === false ? "✗" : "•";
        item.innerHTML = `<b></b> <span></span>`;
        item.querySelector("b").textContent = `${mark} ${step.domain} · ${step.title}`;
        item.querySelector("span").textContent = step.detail;
        return item;
      }));
      stepList.hidden = data.steps.length === 0;
      status.textContent = `${data.title} · ${data.verdict}${data.note ? " · " + data.note : ""}`;
    } catch (error) {
      status.textContent = error.message;
    }
  }

  function selectModel() {
    const control = controls[model.value];
    form.hidden = !control;
    if (control) {
      el("[data-parameter-label]").textContent = control.label;
      parameter.min = control.min;
      parameter.max = control.max;
      parameter.step = control.step;
      parameter.value = control.initial;
      form.querySelector("button").textContent = model.value === "cell" ? "Show" : "Run";
    }
    load();
  }

  function selectScale() {
    const empty = !catalog.length;
    scaleBlock.hidden = empty;
    endpoints.hidden = empty;
    modelLabel.hidden = empty;
    if (empty) {
      form.hidden = true;
      model.replaceChildren();
      sequence++;
      chartPanel.hidden = true;
      photo?.show(null);
      showScene(null);
      status.textContent = `No ${MODULES[module]} models in the viewer yet.`;
      return;
    }
    const exponent = Number(slider.value);
    const physicalScale = formatLength(10 ** exponent);
    el("[data-scale-label]").textContent = physicalScale;
    slider.setAttribute("aria-valuetext", physicalScale);
    const bands = [...new Set(catalog.map((item) => item.band))];
    const closest = bands.reduce((best, band) =>
      Math.abs(band - exponent) < Math.abs(best - exponent) ? band : best);
    const available = catalog.filter((item) => item.band === closest);
    const previous = model.value;
    model.replaceChildren(...available.map((item) =>
      new Option(`${item.title} · ${item.domain}`, item.id)));
    if (available.some((item) => item.id === previous)) model.value = previous;
    selectModel();
  }

  function applyModuleLabel() {
    moduleSelect.value = module;
    title.textContent = `${MODULES[module]} simulator`;
    panel.dataset.module = module;
  }

  async function loadCatalog() {
    const token = ++sequence;
    status.textContent = "Loading models…";
    slider.disabled = true;
    model.disabled = true;
    const data = await request(module === "everything" ? {} : {module});
    if (token !== sequence) return false;
    catalog = data.models;
    slider.disabled = false;
    model.disabled = false;
    // Start the slider at a band this module actually has.
    if (catalog.length && !catalog.some((item) => item.band === Number(slider.value))) {
      slider.value = String(Math.max(...catalog.map((item) => item.band)));
    }
    return true;
  }

  async function setModule(next, {updateUrl = true} = {}) {
    module = normalizeModule(next);
    applyModuleLabel();
    shownSeq = null;
    if (updateUrl) {
      try {
        const url = new URL(location.href);
        url.searchParams.set("view", module);
        history.replaceState(history.state, "", url);
      } catch { /* not fatal */ }
    }
    if (panel.hidden) { catalog = undefined; return; }
    try {
      if (await loadCatalog()) { selectScale(); pollLatest(); }
    } catch (error) {
      status.textContent = error.message;
    }
  }

  applyModuleLabel();
  moduleSelect.addEventListener("change", () => setModule(moduleSelect.value));
  el("[data-close]").addEventListener("click", close);
  setInterval(pollLatest, 1500);
  slider.addEventListener("input", selectScale);
  model.addEventListener("change", selectModel);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    load(parameter.valueAsNumber);
  });

  return {
    close,
    get module() { return module; },
    setModule,
    async open(nextModule) {
      if (nextModule !== undefined && normalizeModule(nextModule) !== module) {
        module = normalizeModule(nextModule);
        applyModuleLabel();
        catalog = undefined;
      }
      if (!panel.hidden) return;
      panel.hidden = false;
      viewport.classList.add("everything-open");
      try {
        if (!catalog && !(await loadCatalog())) return;
        selectScale();
        slider.focus();
        pollLatest();
      } catch (error) {
        if (token === sequence) status.textContent = error.message;
      }
    },
  };
}
