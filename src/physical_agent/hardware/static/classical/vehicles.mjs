// Steady-state estimates. Inputs use kilometres per hour and SI units.
export function estimateVehicle(vehicle, speedKph, airDensity) {
  const speed = speedKph / 3.6;
  const wheelRpm = speed * 60 / (Math.PI * vehicle.tireDiameter);
  const drag = 0.5 * airDensity * speed ** 2 * vehicle.dragCoefficient * vehicle.frontalArea;
  return {
    rpm: wheelRpm * vehicle.gearRatio * vehicle.finalDrive,
    drag,
    aeroPowerKw: drag * speed / 1000,
  };
}

export function remainingServiceHours(interval, operated) {
  return interval - operated;
}

const fields = [
  { name: "tireDiameter", label: "Loaded rolling diameter (m)", min: 0.05, max: 4, baseline: 0.64, candidate: 0.64 },
  { name: "gearRatio", label: "Selected gear ratio", min: 0.01, max: 30, baseline: 0.85, candidate: 0.78 },
  { name: "finalDrive", label: "Final drive ratio", min: 0.01, max: 30, baseline: 3.9, candidate: 3.9 },
  { name: "frontalArea", label: "Frontal area (m²)", min: 0.01, max: 50, baseline: 2.2, candidate: 2.2 },
  { name: "dragCoefficient", label: "Drag coefficient (Cd)", min: 0, max: 10, baseline: 0.32, candidate: 0.28 },
];

function populateInputs(form, variant) {
  const container = form.querySelector(`#${variant}`);
  for (const field of fields) {
    const label = document.createElement("label");
    label.textContent = field.label;
    const input = document.createElement("input");
    Object.assign(input, {
      type: "number",
      name: `${variant}-${field.name}`,
      min: field.min,
      max: field.max,
      value: field[variant],
      step: "any",
      required: true,
    });
    label.append(input);
    container.append(label);
  }
}

function renderComparison(form) {
  const inputs = new FormData(form);
  const vehicle = variant => Object.fromEntries(
    fields.map(({ name }) => [name, Number(inputs.get(`${variant}-${name}`))]),
  );
  const maxSpeed = Number(inputs.get("speed"));
  const density = Number(inputs.get("density"));
  const baseline = vehicle("baseline");
  const candidate = vehicle("candidate");
  const rows = Array.from({ length: 7 }, (_, index) => {
    const speed = maxSpeed * index / 6;
    const a = estimateVehicle(baseline, speed, density);
    const b = estimateVehicle(candidate, speed, density);
    const row = document.createElement("tr");
    [
      speed.toFixed(1), a.rpm.toFixed(0), b.rpm.toFixed(0),
      a.drag.toFixed(1), b.drag.toFixed(1),
      a.aeroPowerKw.toFixed(2), b.aeroPowerKw.toFixed(2),
    ].forEach((value, column) => {
      const cell = document.createElement(column === 0 ? "th" : "td");
      if (column === 0) cell.scope = "row";
      cell.textContent = value;
      row.append(cell);
    });
    return row;
  });
  document.querySelector("#comparison-rows").replaceChildren(...rows);
  const a = estimateVehicle(baseline, maxSpeed, density);
  const b = estimateVehicle(candidate, maxSpeed, density);
  const powerDelta = (b.aeroPowerKw - a.aeroPowerKw).toFixed(2);
  document.querySelector("#comparison-status").textContent =
    `At ${maxSpeed} km/h, the candidate is estimated at ${Math.round(b.rpm)} rpm versus ${Math.round(a.rpm)} rpm for the baseline. Aerodynamic power change: ${powerDelta} kW.`;
}

const form = globalThis.document?.querySelector("#vehicle-comparison");
if (form) {
  populateInputs(form, "baseline");
  populateInputs(form, "candidate");
  form.addEventListener("submit", event => {
    event.preventDefault();
    renderComparison(form);
  });
  renderComparison(form);
}

const lifeForm = globalThis.document?.querySelector("#part-life");
if (lifeForm) {
  lifeForm.addEventListener("input", () => {
    document.querySelector("#part-life-results").textContent = "";
  });
  lifeForm.addEventListener("submit", event => {
    event.preventDefault();
    const inputs = new FormData(lifeForm);
    const hours = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
    const part = (prefix, fallback) => {
      const name = inputs.get(`${prefix}Name`).trim() || fallback;
      const remaining = remainingServiceHours(
        Number(inputs.get(`${prefix}Interval`)),
        Number(inputs.get(`${prefix}Used`)),
      );
      return { name, remaining };
    };
    const describe = ({ name, remaining }) => {
      if (remaining < 0) return `${name} is ${hours.format(-remaining)} operating hours past its service interval.`;
      if (remaining === 0) return `${name} has reached its service interval.`;
      return `${name} has an estimated ${hours.format(remaining)} operating hours until service.`;
    };
    const installed = part("installed", "Installed part");
    const candidate = part("candidate", "Replacement candidate");
    const difference = Math.max(0, candidate.remaining) - Math.max(0, installed.remaining);
    const ranking = difference === 0
      ? "Both have the same estimated hours remaining."
      : `${difference > 0 ? candidate.name : installed.name} has ${hours.format(Math.abs(difference))} more estimated operating hours until service.`;
    document.querySelector("#part-life-results").textContent =
      `${describe(installed)} ${describe(candidate)} ${ranking}`;
  });
}
