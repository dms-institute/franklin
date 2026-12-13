import {
  vehicleModel,
  fit,
  kinds,
  validate,
  mesh,
  pack,
  placed,
  stl,
  threeMF,
} from "./geometry.js";
import { zipSync } from "./zip.js";
const $ = (id) => document.getElementById(id),
  auto = location.pathname.startsWith("/auto");
const msg = (s) => ($("message").textContent = s);
function action(id, fn, event = "click") {
  $(id).addEventListener(event, async (e) => {
    msg("");
    try {
      await fn(e);
    } catch (err) {
      msg(err.message);
    }
  });
}
function options(id, list) {
  $(id).replaceChildren(...list.map((s) => new Option(s, s)));
}
function fields(id, labels) {
  for (const [key, label] of Object.entries(labels)) {
    const l = document.createElement("label"),
      i = document.createElement("input");
    l.textContent = label + " (mm)";
    i.type = "number";
    i.step = "any";
    i.id = key;
    l.append(i);
    $(id).append(l);
    if (id !== "bed") $("target").add(new Option(label, key));
  }
}
const profiles = {
  "Bambu Lab A1 mini": [180, 180, 180],
  "Bambu Lab A1": [256, 256, 256],
  "Prusa MK4S": [250, 210, 220],
  "Prusa MINI+": [180, 180, 180],
  "Generic / custom": [220, 220, 250],
};
const partKeys = { w: "Width", d: "Depth", h: "Height", t: "Wall / floor" },
  carKeys = {
    L: "Vehicle length",
    W: "Vehicle width",
    H: "Vehicle height",
    B: "Wheelbase",
  },
  bedKeys = { X: "Bed width", Y: "Bed depth", Z: "Build height", gap: "Gap" };
function assign(obj) {
  for (const [k, v] of Object.entries(obj)) $(k).value = v;
}
const read = (keys) =>
  Object.fromEntries(Object.keys(keys).map((k) => [k, $(k).valueAsNumber]));
const part = () => ({ kind: $("kind").value, ...read(partKeys) });
let queue = [],
  angle = 0.6,
  tilt = 0.62;
document.title = $("title").textContent = auto
  ? "Franklin Auto"
  : "Franklin Print";
$("vehicle").hidden = !auto;
$("layout").hidden = auto;
$("send").textContent = auto ? "Open in Print →" : "Add to plates";
options("kind", kinds);
options("printer", Object.keys(profiles));
fields("dims", partKeys);
if (auto) fields("carDims", carKeys);
fields("bed", bedKeys);
$("fitPanel").hidden = !auto;
const fitKeys = {
  mw: "Measured width",
  md: "Measured depth",
  mh: "Height / depth",
  mc: "Clearance per side",
};
if (auto) {
  fields("fitDims", fitKeys);
  $("mc").value = 0.5;
}
action("fit", () => {
  const { mw, md, mh, mc } = read(fitKeys);
  assign(fit($("purpose").value, mw, md, mh, part().t, mc));
  render();
});
function profile() {
  const [X, Y, Z] = profiles[$("printer").value];
  assign({ X, Y, Z, gap: 4 });
  layout();
}
const cars = [
  ["2026 Honda Jazz Hybrid Elegance", "jazz", 4089, 1694, 1526, 2517],
  ["2026 Honda Jazz Hybrid Advance", "jazz", 4089, 1694, 1526, 2517],
  ["2026 Honda Jazz Crosstar Advance", "jazz", 4105, 1725, 1526, 2520],
  ["2027 Honda Civic Hybrid Elegance", "civic", 4560, 1802, 1408, 2734],
  ["2026 Honda CR-V Hybrid Elegance AWD", "cr-v", 4706, 1866, 1684, 2700],
  ["Honda HR-V Hybrid Elegance (check year)", "hr-v", 4355, 1790, 1582, 2610],
];
options("catalog", [...cars.map((c) => c[0] + " · UK"), "Custom measurements"]);
function customVehicle() {
  $("catalog").selectedIndex = cars.length;
  $("citation").hidden = true;
}
function catalog() {
  const row = cars[$("catalog").selectedIndex];
  const [, slug, L, W, H, B] = row || ["", "", "", "", "", ""];
  $("citation").hidden = !row;
  const source = row
    ? "https://www.honda.co.uk/cars/new/" + slug + "-hybrid/specifications.html"
    : "";
  $("manufacturer").href = source;
  assign({ identity: row ? $("catalog").value : "", source, L, W, H, B });
  vehicle();
}
function vehicle() {
  const { L, W, H, B } = read(carKeys),
    svg = $("car");
  svg.replaceChildren();
  if (![L, W, H, B].every((n) => n > 0 && n <= 30000) || B >= L) return false;
  const s = Math.min(524 / L, 230 / (W + H)),
    l = L * s,
    w = W * s,
    h = H * s,
    b = B * s,
    x = (640 - l) / 2,
    y = 32 + h,
    r = Math.min(h * 0.21, (l - b) / 4, b / 5);
  svg.innerHTML = `<g transform="translate(${x},0)" font-family="system-ui" font-size="13" fill="#145c54">
 <text x="${l / 2}" y="20" text-anchor="middle">${L} mm</text>
 <g stroke="#227469" fill="#d2ece3"><rect y="32" width="${l}" height="${h}" fill="none" stroke-dasharray="5 5"/>
 <path d="M0 ${y - r} V${32 + h * 0.54} L${l * 0.19} ${32 + h * 0.45} L${l * 0.37} 32 H${l * 0.81} L${l} ${32 + h * 0.4} V${y - r}Z"/>
 ${[(l - b) / 2, (l + b) / 2].map((cx) => `<circle cx="${cx}" cy="${y - r}" r="${r}" fill="#214341"/>`).join("")}
 <path d="M${(l - b) / 2} ${y + 9}h${b}"/>
 <rect y="${y + 43}" width="${l}" height="${w}" rx="${w * 0.15}"/></g>
 <text x="${l / 2}" y="${y + 28}" text-anchor="middle">Wheelbase · ${B} mm</text>
 <text x="${l + 5}" y="${32 + h / 2}">${H}</text><text x="${l + 5}" y="${y + 43 + w / 2}">${W}</text></g>`;
  return true;
}
function requireVehicle() {
  if (!vehicle())
    throw Error("Enter dimensions and a wheelbase shorter than the vehicle.");
}
action("catalog", catalog, "change");
action("decode", async () => {
  const vin = $("vin").value.trim().toUpperCase();
  if (!/^[A-HJ-NPR-Z0-9]{17}$/.test(vin))
    throw Error("Enter a 17-character VIN without I, O or Q.");
  const res = await fetch(
    "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVinValues/" +
      vin +
      "?format=json",
    { referrerPolicy: "no-referrer", signal: AbortSignal.timeout(15000) },
  );
  const row = (await res.json()).Results[0];
  if (!row?.Model || !row.Make || row.ErrorCode !== "0")
    throw Error(
      row?.ErrorText || "No reliable match. Enter the vehicle manually.",
    );
  customVehicle();
  catalog();
  $("identity").value = [row.ModelYear, row.Make, row.Model, row.Trim]
    .filter(Boolean)
    .join(" ");
  msg("Identified via NHTSA. Enter sourced dimensions for this trim.");
});
action("diagram", () => {
  requireVehicle();
  download("vehicle.svg", new XMLSerializer().serializeToString($("car")));
});
action("envelope", () => {
  requireVehicle();
  download("vehicle-concept.3mf", threeMF(vehicleModel(read(carKeys))));
});
function render() {
  const c = $("preview"),
    ctx = c.getContext("2d"),
    p = part();
  ctx.clearRect(0, 0, c.width, c.height);
  $("hint").textContent = ["Plate", "Disc"].includes(p.kind)
    ? "Solid · wall setting ignored."
    : p.kind === "Cover"
      ? "Print open side up. Inner dimensions exclude both walls."
      : "Outer dimensions include walls. Round shapes use elliptical axes.";
  let shape;
  try {
    shape = mesh(p);
  } catch (e) {
    $("hint").textContent = e.message;
    return;
  }
  const { vertices, faces } = shape;
  const C = Math.cos(angle),
    S = Math.sin(angle),
    a = Math.cos(tilt),
    b = Math.sin(tilt);
  const pts = vertices.map(([x, y, z]) => {
    const v = x * S + y * C;
    return [x * C - y * S, v * b - z * a, v * a + z * b];
  });
  const bounds = [0, 1].map((i) => {
    const values = pts.map((p) => p[i]);
    return [Math.min(...values), Math.max(...values)];
  });
  const [[x0, x1], [y0, y1]] = bounds,
    k = Math.min(910 / (x1 - x0), 510 / (y1 - y0));
  const projected = pts.map(([x, y, z]) => [
    540 + (x - (x0 + x1) / 2) * k,
    330 + (y - (y0 + y1) / 2) * k,
    z,
  ]);
  const depth = (f) => f.reduce((sum, i) => sum + pts[i][2], 0);
  for (const f of faces.sort((u, v) => depth(u) - depth(v))) {
    const [A, B, D] = f.map((i) => projected[i]);
    if ((B[0] - A[0]) * (D[1] - A[1]) - (B[1] - A[1]) * (D[0] - A[0]) <= 0)
      continue;
    const [u, v, q] = f.map((i) => vertices[i]),
      dx = v[0] - u[0],
      dy = v[1] - u[1];
    ctx.fillStyle =
      u[2] === v[2] && v[2] === q[2]
        ? "#71c9b2"
        : `hsl(170 43% ${36 + 13 * Math.cos(Math.atan2(dy, dx) + angle)}%)`;
    ctx.beginPath();
    ctx.moveTo(...A.slice(0, 2));
    ctx.lineTo(...B.slice(0, 2));
    ctx.lineTo(...D.slice(0, 2));
    ctx.closePath();
    ctx.strokeStyle = ctx.fillStyle;
    ctx.stroke();
    ctx.fill();
  }
}
$("preview").onpointerdown = (e) => $("preview").setPointerCapture(e.pointerId);
$("preview").onpointermove = (e) => {
  if ($("preview").hasPointerCapture(e.pointerId)) {
    angle += e.movementX * 0.01;
    tilt = Math.max(0.05, Math.min(1.55, tilt + e.movementY * 0.01));
    render();
  }
};
function arrangement() {
  const { X, Y, Z, gap } = read(bedKeys);
  return pack(queue, [X, Y, Z], gap);
}
function layout() {
  $("queue").replaceChildren();
  $("plates").replaceChildren();
  $("all").hidden = true;
  queue.forEach((p, i) => {
    const row = document.createElement("div");
    row.className = "bar";
    row.textContent = `${p.kind} · ${p.w} × ${p.d} × ${p.h}`;
    for (const [name, fn] of [
      [
        "Edit",
        () => {
          assign(p);
          render();
          queue.splice(i, 1);
          layout();
          $("editor").scrollIntoView();
        },
      ],
      [
        "Remove",
        () => {
          queue.splice(i, 1);
          layout();
        },
      ],
    ]) {
      const btn = document.createElement("button");
      btn.textContent = name;
      btn.onclick = fn;
      row.append(btn);
    }
    $("queue").append(row);
  });
  if (!queue.length) {
    $("plates").textContent = "Add a part to see its placement.";
    return;
  }
  const { X, Y } = read(bedKeys);
  try {
    arrangement().forEach((plate, i) => {
      const fig = document.createElement("figure");
      fig.innerHTML = `<svg viewBox="0 0 ${X} ${Y}">${plate.map(({ x, y, w, d }, j) => `<rect x="${x}" y="${Y - y - d}" width="${w}" height="${d}" fill="${j % 2 ? "#194b51" : "#419982"}"/>`).join("")}</svg>Plate ${i + 1} · ${plate.length} pcs `;
      const btn = document.createElement("button");
      btn.textContent = "STL";
      btn.onclick = () =>
        download("plate-" + (i + 1) + ".stl", stl(plate.map(placed)));
      fig.append(btn);
      $("plates").append(fig);
    });
    $("all").hidden = false;
  } catch (e) {
    $("plates").textContent = e.message;
  }
}
async function download(name, data) {
  const blob = new Blob([data]),
    url = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
  if (crypto.subtle) {
    const hash = await crypto.subtle.digest(
      "SHA-256",
      await blob.arrayBuffer(),
    );
    $("digest").textContent =
      name +
      " · SHA-256 " +
      Array.from(new Uint8Array(hash), (v) =>
        v.toString(16).padStart(2, "0"),
      ).join("");
  }
}
action("stl", () => download("part-mm.stl", stl([mesh(part())])));
action("mf", () => download("part.3mf", threeMF([mesh(part())])));
action("all", () =>
  download(
    "plates.zip",
    zipSync(
      Object.fromEntries(
        arrangement().map((plate, i) => [
          "plate-" + (i + 1) + ".3mf",
          threeMF(plate.map(placed)),
        ]),
      ),
    ),
  ),
);
action("clear", () => {
  queue = [];
  layout();
});
action("printer", profile, "change");
action(
  "bed",
  () => {
    $("printer").value = "Generic / custom";
    layout();
  },
  "input",
);
action(
  "identity",
  () => {
    customVehicle();
    assign({ L: "", W: "", H: "", B: "", source: "" });
    vehicle();
  },
  "input",
);
action("dims", render, "input");
action("kind", render, "change");
action(
  "carDims",
  () => {
    customVehicle();
    if (!$("source").value.startsWith("User edited"))
      $("source").value = "User edited · " + $("source").value;
    vehicle();
  },
  "input",
);
let reference = null;
function project() {
  validate(part());
  return {
    version: 1,
    unit: "mm",
    physical_validation: false,
    part: part(),
    queue,
    printer: $("printer").value,
    bed: read(bedKeys),
    vehicle: auto
      ? {
          identity: $("identity").value,
          source: $("source").value,
          ...read(carKeys),
        }
      : reference,
  };
}
function restore(data) {
  if (
    data.version !== 1 ||
    data.unit !== "mm" ||
    !Array.isArray(data.queue) ||
    data.queue.length > 100 ||
    !Object.hasOwn(profiles, data.printer)
  )
    throw Error("Expected a Franklin mm project.");
  const clean = (p) => {
    validate(p);
    const { kind, w, d, h, t } = p;
    return { kind, w, d, h, t };
  };
  const current = clean(data.part),
    parts = data.queue.map(clean);
  const { X, Y, Z, gap } = data.bed;
  if (![X, Y, Z, gap].every(Number.isFinite)) throw Error("Invalid bed.");
  const car = data.vehicle;
  if (
    car &&
    (!["identity", "source"].every((k) => typeof car[k] === "string") ||
      !Object.keys(carKeys).every(
        (k) => car[k] === null || Number.isFinite(car[k]),
      ))
  )
    throw Error("Invalid vehicle.");
  reference = car;
  if (auto && car) {
    customVehicle();
    for (const key of ["identity", "source", ...Object.keys(carKeys)])
      $(key).value = car[key] ?? "";
    vehicle();
  }
  queue = parts;
  assign(current);
  assign({ printer: data.printer, X, Y, Z, gap });
  render();
  layout();
}
action("save", () =>
  download("franklin.json", JSON.stringify(project(), null, 2)),
);
action(
  "open",
  async () => {
    const f = $("open").files[0];
    if (f.size > 200000) throw Error("Project too large.");
    restore(JSON.parse(await f.text()));
  },
  "change",
);
action("send", () => {
  const data = project();
  if (auto) {
    sessionStorage.setItem(
      "franklin-part",
      JSON.stringify({ ...data, queue: [data.part] }),
    );
    location.href = "/print?from=auto";
    return;
  }
  if (queue.length >= 100) throw Error("Maximum 100 parts.");
  queue.push(data.part);
  layout();
});
const photo = $("photo"),
  ctx = photo.getContext("2d"),
  video = $("video"),
  original = document.createElement("canvas");
let points = [],
  mediaURL;
function distance(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}
function measurement() {
  const span = $("scale").valueAsNumber;
  if (points.length !== 4 || !(span > 0) || distance(points[0], points[1]) < 5)
    throw Error(
      "Choose a positive scale and four points. Ruler must span at least five pixels.",
    );
  return +(
    (span * distance(points[2], points[3])) /
    distance(points[0], points[1])
  ).toFixed(2);
}
function annotate() {
  if (photo.hidden) return;
  ctx.drawImage(original, 0, 0);
  ctx.lineWidth = photo.width / 300;
  points.forEach(({ x, y }, i) => {
    ctx.strokeStyle = ctx.fillStyle = i < 2 ? "#ffb400" : "#00edef";
    ctx.beginPath();
    ctx.arc(x, y, photo.width / 120, 0, Math.PI * 2);
    ctx.fill();
    if (i % 2) {
      ctx.beginPath();
      ctx.moveTo(points[i - 1].x, points[i - 1].y);
      ctx.lineTo(x, y);
      ctx.stroke();
    }
  });
  $("measure").textContent =
    points.length < 4
      ? ["Ruler start", "Ruler end", "Part start", "Part end"][points.length]
      : "Check ruler";
  if (points.length === 4)
    $("measure").textContent = measurement() + " mm · planar estimate";
}
function capture(src, w, h) {
  if (!w || !h) throw Error("Wait for the media to load.");
  const scale = Math.min(1, 1600 / Math.max(w, h));
  original.width = photo.width = w * scale;
  original.height = photo.height = h * scale;
  original.getContext("2d").drawImage(src, 0, 0, photo.width, photo.height);
  photo.hidden = false;
  points = [];
  annotate();
}
action(
  "media",
  async () => {
    const file = $("media").files[0];
    video.pause();
    video.removeAttribute("src");
    photo.hidden = video.hidden = $("frame").hidden = true;
    points = [];
    $("measure").textContent = "";
    if (mediaURL) URL.revokeObjectURL(mediaURL);
    mediaURL = URL.createObjectURL(file);
    if (file.type.startsWith("video/")) {
      video.hidden = $("frame").hidden = false;
      video.src = mediaURL;
      return;
    }
    const img = new Image();
    img.src = mediaURL;
    await img.decode();
    if (img.src === mediaURL) capture(img, img.naturalWidth, img.naturalHeight);
  },
  "change",
);
video.onerror = () => msg("Unsupported video. Try MP4 or a still image.");
action("frame", () => {
  video.pause();
  capture(video, video.videoWidth, video.videoHeight);
});
action("photo", (e) => {
  if (points.length === 4) points = [];
  const r = photo.getBoundingClientRect();
  points.push({
    x: ((e.clientX - r.left) * photo.width) / r.width,
    y: ((e.clientY - r.top) * photo.height) / r.height,
  });
  annotate();
});
action("scale", annotate, "input");
action("reset", () => {
  points = [];
  annotate();
});
action("apply", () => {
  const input = $($("target").value);
  input.value = measurement();
  input.dispatchEvent(new Event("input", { bubbles: true }));
});
action("suggest", async () => {
  const prompt = $("prompt").value.trim(),
    vision = $("vision").checked;
  if (!prompt || (vision && photo.hidden))
    throw Error("Describe the object and supply any selected reference frame.");
  const request = {
    model: $("model").value,
    stream: false,
    format: "json",
    options: { seed: 42, temperature: 0 },
    prompt: `Propose a simple non-load-bearing cosmetic object. Return JSON only with kind (one of ${kinds.join(", ")}), w (outer width), d (outer depth), h (height), t (wall and floor thickness, use 1 for solid shapes). All dimensions are positive numbers in millimeters. Use current dimensions for missing sizes. Current: ${JSON.stringify(part())}. Request: ${prompt}`,
  };
  if (vision) request.images = [original.toDataURL("image/jpeg").split(",")[1]];
  $("suggest").disabled = true;
  try {
    const res = await fetch("http://localhost:11434/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(request),
      signal: AbortSignal.timeout(90000),
    });
    if (!res.ok)
      throw Error("Check your Ollama model name and origin permissions.");
    const { kind, w, d, h, t } = JSON.parse((await res.json()).response);
    validate({ kind, w, d, h, t });
    assign({ kind, w, d, h, t });
    render();
    msg("AI estimate · check every dimension before export.");
  } finally {
    $("suggest").disabled = false;
  }
});
assign({ kind: "Tray", w: 98, d: 64, h: 22, t: 2 });
profile();
if (auto) catalog();
render();
if (!auto && new URLSearchParams(location.search).get("from") === "auto") {
  try {
    restore(JSON.parse(sessionStorage.getItem("franklin-part")));
    msg(
      "Imported " +
        (reference?.identity || "Auto") +
        " part. Check dimensions before printing.",
    );
  } catch {
    msg("No valid Auto project in this tab. Open a saved project.");
  }
}
