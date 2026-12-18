// Fixed gear, locked drivetrain, and loaded tire diameter in metres.
export function engineRpm(vehicle, speedMps) {
  const wheelRpm = speedMps * 60 / (Math.PI * vehicle.tireDiameter);
  return wheelRpm * vehicle.gearRatio * vehicle.finalDrive;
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

function drawDrag(rows) {
  const canvas = document.querySelector("#drag-chart");
  const chart = canvas.getContext("2d");
  const left = 70;
  const bottom = 214;
  const width = 575;
  const height = 175;
  const peak = Math.max(1, ...rows.flatMap(row => row.loads.map(load => load.drag_n)));
  const maxSpeed = rows.at(-1).airspeed_m_s * 3.6;

  chart.clearRect(0, 0, canvas.width, canvas.height);
  chart.font = "14px system-ui";
  chart.fillStyle = "#8a97a8";
  chart.strokeStyle = "#8a97a8";
  chart.strokeRect(left, bottom - height, width, height);
  chart.fillText("Drag (N)", left, 24);
  chart.fillText(peak.toFixed(1), 8, bottom - height + 5);
  chart.fillText("0", 45, bottom);
  chart.fillText("0", left, bottom + 22);
  chart.fillText(`${maxSpeed.toFixed(1)} km/h`, left + width - 85, bottom + 22);
  for (const [index, color] of ["#5597e7", "#c16f2e"].entries()) {
    chart.strokeStyle = color;
    chart.fillStyle = color;
    chart.lineWidth = 2;
    chart.beginPath();
    for (const [rowIndex, row] of rows.entries()) {
      const x = left + width * row.airspeed_m_s * 3.6 / maxSpeed;
      const y = bottom - height * row.loads[index].drag_n / peak;
      if (rowIndex === 0) chart.moveTo(x, y);
      else chart.lineTo(x, y);
    }
    chart.stroke();
    chart.fillText(["Baseline", "Candidate"][index], 430 + index * 95, 24);
  }
}

export async function renderComparison(form) {
  const status = document.querySelector("#comparison-status");
  const table = document.querySelector("#comparison-rows");
  const chart = document.querySelector("#drag-chart");
  const button = form.querySelector("button[type=submit]");
  const inputs = new FormData(form);
  const vehicles = ["baseline", "candidate"].map(variant => Object.fromEntries(
    fields.map(({ name }) => [name, Number(inputs.get(`${variant}-${name}`))]),
  ));
  const maxSpeed = Number(inputs.get("speed"));
  button.disabled = true;
  table.replaceChildren();
  chart.hidden = true;
  status.textContent = "Calculating drag with Franklin Classical…";
  try {
    const response = await fetch("/api/classical/drag", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        max_airspeed_m_s: maxSpeed / 3.6,
        air_density_kg_m3: Number(inputs.get("density")),
        configurations: vehicles.map(vehicle => ({
          drag_coefficient: vehicle.dragCoefficient,
          frontal_area_m2: vehicle.frontalArea,
        })),
      }),
    });
    const report = await response.json();
    if (!response.ok) throw new Error(report.error || "The Classical calculation failed.");
    const rows = report.rows.map(({ airspeed_m_s: speed, loads: [a, b] }) => {
      const row = document.createElement("tr");
      [
        (speed * 3.6).toFixed(1),
        ...vehicles.map(vehicle => engineRpm(vehicle, speed).toFixed(0)),
        a.drag_n.toFixed(1), b.drag_n.toFixed(1),
        (a.aero_power_w / 1000).toFixed(2), (b.aero_power_w / 1000).toFixed(2),
      ].forEach((value, column) => {
        const cell = document.createElement(column === 0 ? "th" : "td");
        if (column === 0) cell.scope = "row";
        cell.textContent = value;
        row.append(cell);
      });
      return row;
    });
    table.replaceChildren(...rows);
    drawDrag(report.rows);
    chart.hidden = false;
    status.textContent = "Analytical estimates using the supplied drag coefficients and frontal areas.";
    return report.rows.at(-1);
  } catch (error) {
    status.textContent = `Comparison unavailable. ${error.message}`;
    throw error;
  } finally {
    button.disabled = false;
  }
}

export function vehicleControls(form) {
  populateInputs(form, "baseline");
  populateInputs(form, "candidate");
  return Array.from(form.querySelectorAll("input[name]"));
}
