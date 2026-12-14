import { scan } from "./scan.js?v=7";
import { brief, propose } from "./coach.js?v=9";
import { coachwork } from "./coachwork.js?v=7";
import {
  parseLibrary,
  referenceMesh,
  scaledMesh,
  storeMesh,
} from "./library.js?v=7";
import {
  vehicleDimensions,
  vehicleModel,
  fit,
  kinds,
  mesh,
  pack,
  stl,
  threeMF,
} from "./geometry.js?v=7";
import { zipSync } from "./zip.js";
const $ = (id) => document.getElementById(id),
  auto = location.pathname.startsWith("/auto");
const countLabel = (n, noun) => n + " " + noun + (n === 1 ? "" : "s");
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
    l.textContent =
      label + (["rx", "ry", "rz"].includes(key) ? " (°)" : " (mm)");
    i.type = "number";
    i.step = "any";
    i.id = id === "props" && ["w", "d", "h"].includes(key) ? "prop" + key : key;
    l.append(i);
    $(id).append(l);
    if (["dims", "carDims", "fitDims", "bodyDims"].includes(id))
      $("target").add(new Option(label, key));
  }
}
const profiles = {
  "Bambu Lab P1S": [256, 256, 256],
  "Bambu Lab X1 Carbon": [256, 256, 256],
  "Prusa XL": [360, 360, 360],
  "Prusa CORE One": [250, 220, 270],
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
import { mountFranklinWorkbenchHUD } from "/static/studio/workbench-hud.mjs?v=1";
import { mountAutoDiagnosticsPanel, mountPrintCatalogPanel } from "./roadmap-panels.js?v=1";
import { build, shapes, feature, importSTL, preset } from "./solid.js?v=7";
const workbench = mountFranklinWorkbenchHUD({
  domain: auto ? "auto" : "print",
  headerActionsEl: document.querySelector("header"),
  viewportContainerEl: $("stage"),
  canvasEl: $("preview"),
  getDomainContext: () => ({
    mode: auto ? "auto" : "print",
    vehicle: $("identity")?.value || "",
    part_kind: $("kind")?.value || "",
    queue_count: queue.length,
  }),
});
for (const [id, viewName] of [
  ["iso", "iso"],
  ["top", "top"],
  ["front", "front"],
  ["side", "side"],
]) {
  const el = document.getElementById(id);
  if (el) el.onclick = () => workbench.scene.orient(viewName);
}
if ($("plus")) $("plus").onclick = () => workbench.scene.magnify(1.25);
if ($("minus")) $("minus").onclick = () => workbench.scene.magnify(0.8);
if ($("wire")) $("wire").onclick = (e) => {
  workbench.scene.drafting = !workbench.scene.drafting;
  e.target.classList.toggle("active", workbench.scene.drafting);
  workbench.scene.draw();
};
const draw = (objects) => {
  workbench.setMeshes(objects || []);
  const items = [];
  if (objects && objects.length) {
    items.push({ label: `${objects.length} solid${objects.length === 1 ? "" : "s"}`, status: "pass" });
  } else {
    items.push({ label: "no solid loaded", status: "warn" });
  }
  if (auto) {
    const idVal = $("identity")?.value?.trim();
    items.push({ label: idVal ? `vehicle: ${idVal}` : "vehicle: unspecified", status: idVal ? "pass" : "warn" });
  } else {
    items.push({ label: `plate queue: ${queue.length}`, status: queue.length ? "pass" : "warn" });
  }
  workbench.setValidation(items);
};
let current,
  selected = -1,
  queue = [],
  reference = null,
  tab = "",
  displayPlate = 0,
  showVehicle = false;
let partColor = [35, 145, 148];
function rgb(hex) {
  return [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
}
for (const [name, hex] of Object.entries({
  Lagoon: "#239194",
  Cobalt: "#3578b9",
  Copper: "#c67844",
  Pearl: "#bbc4ce",
  Graphite: "#424f62",
  Berry: "#b84976",
})) {
  const swatch = document.createElement("button");
  swatch.title = name;
  swatch.setAttribute("aria-label", name);
  swatch.style.background = hex;
  swatch.onclick = () => {
    if (showVehicle) $("paint").value = hex;
    else partColor = rgb(hex);
    render();
  };
  $("finishes").append(swatch);
}
const past = [],
  future = [];
const mountKeys = { mx: "Longitudinal", my: "Lateral", mz: "Elevation" };
const props = {
  w: "Width",
  d: "Depth",
  h: "Height",
  x: "X",
  y: "Y",
  z: "Z",
  rx: "Rotate X",
  ry: "Rotate Y",
  rz: "Rotate Z",
};
fields("props", props);
fields("position", mountKeys);
assign({ mx: 2000, my: 800, mz: 600 });
$("mount").hidden = !auto;
$("printing").hidden = auto;
document.title = $("title").textContent = auto
  ? "Franklin Auto"
  : "Franklin Print";
$("vehicle").hidden = !auto;
$("layout").hidden = auto;
if (auto) mountAutoDiagnosticsPanel($("left"));
else mountPrintCatalogPanel($("left"));
$("send").textContent = auto ? "Open in Print →" : "Add to plates";
options("kind", kinds);
options("printer", Object.keys(profiles));
fields("dims", partKeys);
const bodyKeys = {
  overhang: "Front overhang",
  diameter: "Tire diameter",
  roofStart: "Roof start from nose",
  roofEnd: "Roof end from nose",
};
if (auto) {
  fields("carDims", carKeys);
  fields("bodyDims", bodyKeys);
}
function vehicleData() {
  const data = read(carKeys);
  for (const key of Object.keys(bodyKeys))
    if ($(key).value !== "") data[key] = $(key).valueAsNumber;
  return data;
}
function resetBody() {
  for (const key of Object.keys(bodyKeys)) $(key).value = "";
}
action(
  "bodyDims",
  () => {
    showVehicle = true;
    render();
  },
  "input",
);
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
  assign({ mc: 0.5, mw: 110, md: 76, mh: 22 });
}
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
const builtin = cars.map(([name, slug, L, W, H, B]) => ({
  identity: name + " · UK",
  source:
    "https://www.honda.co.uk/cars/new/" + slug + "-hybrid/specifications.html",
  L,
  W,
  H,
  B,
}));
let own = [],
  filtered = [],
  attached = null,
  meshKey = "";
try {
  const data = localStorage.getItem("franklin.cars");
  if (data) own = parseLibrary(JSON.parse(data));
} catch {
  msg("Local vehicle records unavailable.");
}
function filterCars() {
  const search = $("findCar").value.trim().toLowerCase();
  filtered = [...own, ...builtin].filter((row) =>
    search
      .split(/\s+/)
      .every((word) => row.identity.toLowerCase().includes(word)),
  );
  options("catalog", [
    ...filtered.map((row) => row.identity),
    "Custom measurements",
  ]);
}
function customVehicle() {
  $("matches").textContent = "";
  $("catalog").selectedIndex = filtered.length;
  $("citation").hidden = true;
  attached = null;
  meshKey = "";
  $("cadStatus").textContent = "No mesh attached.";
}
async function loadMesh() {
  const key = (meshKey = $("identity").value);
  attached = null;
  $("cadStatus").textContent = "No mesh attached.";
  if (!key || !globalThis.indexedDB) return;
  try {
    const record = await storeMesh(key);
    if (key !== meshKey || !record) return;
    scaledMesh(record, vehicleData());
    attached = record;
    $("cadStatus").textContent = record.name + " · scaled locally";
    render();
  } catch (e) {
    $("cadStatus").textContent = e.message;
  }
}
function catalog() {
  $("matches").textContent = "";
  resetBody();
  const row = filtered[$("catalog").selectedIndex];
  $("citation").hidden = !builtin.includes(row);
  if (builtin.includes(row)) $("manufacturer").href = row.source;
  assign(row || { identity: "", source: "", L: "", W: "", H: "", B: "" });
  $("bodyStyle").value = /CR-V|HR-V|Crosstar/.test(row?.identity)
    ? "Crossover"
    : /Civic/.test(row?.identity)
      ? "Saloon"
      : "Hatchback";
  loadMesh();
  vehicle();
  if (current) render();
}
filterCars();
action(
  "findCar",
  () => {
    filterCars();
    const picker = $("catalog");
    const choice = new Option("Choose a reference…", "");
    choice.disabled = true;
    picker.add(choice);
    picker.selectedIndex = choice.index;
    $("matches").textContent = filtered.length
      ? countLabel(filtered.length, "matching vehicle") +
        ". Choose a reference to apply it."
      : "No matches. Try fewer words or select Custom measurements. Your vehicle is unchanged.";
  },
  "input",
);
action("sampleCars", () =>
  download("vehicle-references.json", JSON.stringify(builtin, null, 2)),
);
action(
  "records",
  async () => {
    const file = $("records").files[0];
    if (file.size > 5000000) throw Error("Limit record files to 5 MB.");
    const records = parseLibrary(JSON.parse(await file.text()));
    const merged = Array.from(
      new Map([...own, ...records].map((row) => [row.identity, row])).values(),
    );
    if (merged.length > 10000) throw Error("Store at most 10,000 records.");
    localStorage.setItem("franklin.cars", JSON.stringify(merged));
    own = merged;
    $("findCar").value = "";
    filterCars();
    $("catalog").value = records[0].identity;
    catalog();
    msg(records.length + " references loaded.");
  },
  "change",
);
action(
  "carSTL",
  async () => {
    requireVehicle();
    const key = $("identity").value,
      file = $("carSTL").files[0];
    if (!key || !$("source").value.trim())
      throw Error("Enter vehicle identity and source before attaching CAD.");
    if (file.size > 16000000)
      throw Error("Maximum vehicle mesh size is 16 MB.");
    const record = {
      ...referenceMesh(await file.arrayBuffer()),
      name: file.name,
    };
    scaledMesh(record, vehicleData());
    await storeMesh(key, record);
    await loadMesh();
  },
  "change",
);
action("unlink", async () => {
  await storeMesh($("identity").value, null);
  await loadMesh();
  render();
});
for (const key of ["paint", "bodyStyle"]) action(key, render, "input");
action("showcase", () => {
  requireVehicle();
  if (attached) throw Error("Use the reference export for your attached STL.");
  download(
    "vehicle-presentation.3mf",
    threeMF(
      coachwork(vehicleData(), rgb($("paint").value), $("bodyStyle").value),
    ),
  );
});
function vehicleObjects() {
  return attached
    ? [scaledMesh(attached, vehicleData())]
    : vehicleModel(vehicleData());
}
function vehicle() {
  const { L, W, H, B } = read(carKeys),
    svg = $("car");
  svg.replaceChildren();
  if (![L, W, H, B].every((n) => n > 0 && n <= 30000) || B >= L) return false;
  let geometry;
  try {
    geometry = vehicleDimensions(vehicleData());
  } catch {
    return false;
  }
  const s = Math.min(524 / L, 230 / (W + H)),
    l = L * s,
    w = W * s,
    h = H * s,
    b = B * s,
    x = (640 - l) / 2,
    y = 32 + h,
    r = geometry.r * s,
    front = geometry.front * s;
  svg.innerHTML = `<g transform="translate(${x},0)" font-family="system-ui" font-size="13" fill="#145c54">
 <text x="${l / 2}" y="20" text-anchor="middle">${L} mm</text>
 <g stroke="#227469" fill="#d2ece3"><rect y="32" width="${l}" height="${h}" fill="none" stroke-dasharray="5 5"/>
 <path d="M0 ${y - r} V${32 + h * 0.54} L${geometry.start * s * 0.51} ${32 + h * 0.45} L${geometry.start * s} 32 H${geometry.end * s} L${l} ${32 + h * 0.4} V${y - r}Z"/>
 ${[front, front + b].map((cx) => `<circle cx="${cx}" cy="${y - r}" r="${r}" fill="#214341"/>`).join("")}
 <path d="M${front} ${y + 9}h${b}"/>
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
  download("vehicle-concept.3mf", threeMF(vehicleObjects()));
});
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
const photo = $("photo"),
  ctx = photo.getContext("2d"),
  video = $("video"),
  original = document.createElement("canvas");
let tracing = false,
  points = [],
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
    if (i % 2 && (!tracing || i === 1)) {
      ctx.beginPath();
      ctx.moveTo(points[i - 1].x, points[i - 1].y);
      ctx.lineTo(x, y);
      ctx.stroke();
    }
  });
  $("measure").textContent =
    points.length < 4
      ? [
          "1/4 · Tap the start of the ruler span",
          "2/4 · Tap the end of the ruler span",
          "3/4 · Tap the start of the part",
          "4/4 · Tap the end of the part",
        ][points.length]
      : "Check ruler";
  if (tracing) {
    ctx.beginPath();
    points.slice(2).forEach((p) => ctx.lineTo(p.x, p.y));
    ctx.closePath();
    ctx.strokeStyle = "#ff7744";
    ctx.stroke();
    $("measure").textContent = points.length - 2 + " outline points";
  } else if (points.length === 4)
    $("measure").textContent = measurement() + " mm · planar estimate";
}
function capture(src, w, h) {
  if (!w || !h) throw Error("Wait for the media to load.");
  const scale = Math.min(1, 1600 / Math.max(w, h));
  original.width = photo.width = w * scale;
  original.height = photo.height = h * scale;
  original.getContext("2d").drawImage(src, 0, 0, photo.width, photo.height);
  photo.hidden = false;
  $("useFrame").hidden = false;
  $("vision").checked = false;
  render();
  tracing = false;
  points = [];
  annotate();
}
function clearMedia() {
  $("useFrame").hidden = $("clearMedia").hidden = true;
  $("vision").checked = false;
  $("scanner").hidden = true;
  video.pause();
  video.removeAttribute("src");
  video.load();
  photo.hidden = video.hidden = $("frame").hidden = true;
  tracing = false;
  render();
  points = [];
  $("measure").textContent = "";
  if (mediaURL) URL.revokeObjectURL(mediaURL);
  mediaURL = null;
  original.width = photo.width = 0;
}
action("clearMedia", () => {
  $("media").value = "";
  clearMedia();
});
action(
  "media",
  async () => {
    const file = $("media").files[0];
    if (!file) return;
    clearMedia();
    $("clearMedia").hidden = false;
    mediaURL = URL.createObjectURL(file);
    if (file.type.startsWith("video/")) {
      video.hidden = $("frame").hidden = false;
      $("scanner").hidden = false;
      video.src = mediaURL;
      return;
    }
    const img = new Image();
    img.src = mediaURL;
    try {
      await img.decode();
    } catch {
      if (img.src === mediaURL) msg("Cannot open this image. Try JPEG or PNG.");
      return;
    }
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
  if (!tracing && points.length === 4) points = [];
  if (points.length > 301) throw Error("Maximum 300 vertices.");
  const r = photo.getBoundingClientRect();
  points.push({
    x: ((e.clientX - r.left) * photo.width) / r.width,
    y: ((e.clientY - r.top) * photo.height) / r.height,
  });
  annotate();
});
action("scale", annotate, "input");
action("reset", () => {
  tracing = false;
  points = [];
  annotate();
});
action("apply", () => {
  const input = $($("target").value);
  input.value = measurement();
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
});
action("install", async () => {
  if (!globalThis.LanguageModel)
    throw Error("This browser does not provide a language model.");
  const session = await LanguageModel.create({
    monitor: (m) =>
      m.addEventListener("downloadprogress", (e) =>
        msg("Installing browser model · " + Math.round(e.loaded * 100) + "%"),
      ),
  });
  session.destroy();
  $("provider").value = "browser";
  msg("Browser model ready.");
});
const inspection = [];
$("prompt").addEventListener("input", () => {
  inspection.length = 0;
  $("shot").hidden = $("nextPhoto").hidden = $("inspection").hidden = true;
});
action("suggest", async () => {
  const prompt = $("prompt").value.trim(),
    vision = $("vision").checked;
  if (!prompt) {
    $("prompt").focus();
    throw Error("Describe what you want to make or what went wrong.");
  }
  if (vision && photo.hidden)
    throw Error(
      "Choose a photo or pause a video and select Use paused frame, or uncheck Include selected photo.",
    );
  if (vision && $("provider").value === "browser")
    throw Error(
      "Select Ollama with a vision model to share a frame, or uncheck Include selected photo.",
    );
  $("suggest").disabled = true;
  msg("Reviewing your request…");
  try {
    const candidate = await propose({
      print: !auto,
      history: inspection,
      provider: $("provider").value,
      model: $("ollamaModel").value,
      prompt:
        prompt + " Current dimensions (mm): " + JSON.stringify(read(partKeys)),
      image: vision ? original.toDataURL("image/jpeg").split(",")[1] : null,
      verify: (p) => {
        const checked = clean(p);
        if (solid(checked).pieces !== 1)
          throw Error("Return one connected part.");
        return checked;
      },
      signal: AbortSignal.timeout(90000),
    });
    if (prompt !== $("prompt").value.trim())
      return msg("Brief changed. Try again.");
    if (candidate.guidance) {
      inspection.push(candidate);
      $("shot").textContent = candidate.guidance;
      $("shot").hidden = $("nextPhoto").hidden = $("inspection").hidden = false;
      $("inspection").textContent =
        candidate.guidance + " After choosing a photo, select Review with AI.";
      $("nextPhoto").scrollIntoView({ block: "nearest" });
      return;
    }
    inspection.length = 0;
    $("shot").hidden = $("nextPhoto").hidden = $("inspection").hidden = true;
    change(candidate);
    switchTo("model");
    msg(
      "AI proposal · check dimensions and fit. Undo restores your previous design.",
    );
  } catch (e) {
    throw Error(
      e.message === "Failed to fetch"
        ? "Ollama unavailable. Start the model and allow this origin or use Build from template."
        : e.message,
    );
  } finally {
    $("suggest").disabled = false;
  }
});
action("reconstruct", async () => {
  $("reconstruct").disabled = true;
  $("media").disabled = true;
  try {
    const model = await scan(
      video,
      $("scanHeight").valueAsNumber,
      +$("threshold").value,
      (i) => msg("Extracting silhouette " + i + " of 24…"),
    );
    const f = importSTL(new TextEncoder().encode(stl([model])).buffer);
    replaceWith(f);
    msg("24-view silhouette estimate · verify scale and hidden surfaces.");
  } finally {
    $("reconstruct").disabled = false;
    $("media").disabled = false;
  }
});
function button(parent, label, fn, active = false) {
  const b = document.createElement("button");
  b.textContent = label;
  b.classList.toggle("active", active);
  b.onclick = async () => {
    msg("");
    try {
      await fn();
    } catch (e) {
      msg(e.message);
    }
  };
  $(parent).append(b);
}
const tabs = auto
  ? {
      vehicle: "Vehicle",
      fitPanel: "Fit accessory",
      create: "Create",
      mediaPanel: "Photo & video",
      model: "Edit solid",
    }
  : {
      create: "Create",
      mediaPanel: "Photo & video",
      model: "Edit solid",
      layout: "Build plates",
    };
function switchTo(key) {
  tab = key;
  showVehicle = key === "vehicle";
  $("tools").replaceChildren();
  for (const [id, label] of Object.entries(tabs)) {
    $(id).hidden = id !== key;
    button(
      "tools",
      label,
      () => {
        switchTo(id);
        if (matchMedia("(max-width: 660px)").matches)
          $("left").scrollIntoView({ block: "start" });
      },
      id === key,
    );
    $("tools").lastChild.setAttribute("aria-pressed", String(id === key));
  }
  $("left").scrollTop = 0;
  if (key === "layout") layout();
  render();
}
const cache = new WeakMap();
function solid(p) {
  if (!cache.has(p)) cache.set(p, build(p));
  return cache.get(p);
}
function clean(p) {
  const { kind, w, d, h, t } = p;
  const result = {
    kind,
    w,
    d,
    h,
    t,
    blank: p.blank === true,
    features: (p.features || []).map((f) => {
      const g = { shape: f.shape, op: f.op };
      for (const k of Object.keys(props)) g[k] = f[k];
      if (f.shape === "Sketch") g.path = f.path;
      if (f.shape === "STL") g.tris = f.tris;
      return g;
    }),
  };
  solid(result);
  return result;
}
function change(p, index = -1, record = true) {
  const next = clean(p);
  if (current && record) {
    past.push(current);
    if (past.length > 25) past.shift();
    future.length = 0;
  }
  current = next;
  selected = next.blank && index < 0 ? 0 : index;
  showVehicle = false;
  if (tab === "layout" || tab === "vehicle") switchTo("model");
  sync();
}
function sync() {
  const f = current.features[selected];
  $("base").hidden = !!f;
  $("featurePanel").hidden = !f;
  $("editor").textContent = f ? f.shape + " properties" : "Base geometry";
  const { kind, w, d, h, t } = current;
  assign({ kind, w, d, h, t });
  if (f) {
    for (const key of Object.keys(props))
      $(key === "w" || key === "h" || key === "d" ? "prop" + key : key).value =
        f[key];
    $("mode").value = f.op;
  }
  $("history").replaceChildren();
  const select = (i) => {
    selected = i;
    sync();
  };
  if (!current.blank)
    button("history", "Base · " + current.kind, () => select(-1), selected < 0);
  current.features.forEach((g, i) =>
    button(
      "history",
      i + 1 + " · " + g.op + " " + g.shape,
      () => select(i),
      selected === i,
    ),
  );
  $("undo").disabled = !past.length;
  $("redo").disabled = !future.length;
  render();
}
function edit(p, i) {
  try {
    change(p, i);
  } catch (e) {
    sync();
    throw e;
  }
}
action("undo", () => {
  if (past.length) {
    future.push(current);
    change(past.pop(), -1, false);
  }
});
action("redo", () => {
  if (future.length) {
    past.push(current);
    change(future.pop(), -1, false);
  }
});
function baseChange() {
  edit({ ...current, kind: $("kind").value, ...read(partKeys) }, -1);
}
action("kind", baseChange, "change");
action("dims", baseChange, "change");
function updateFeature() {
  const features = current.features.slice(),
    g = { ...features[selected], op: $("mode").value };
  for (const key of Object.keys(props))
    g[key] = $(
      ["w", "h", "d"].includes(key) ? "prop" + key : key,
    ).valueAsNumber;
  features[selected] = g;
  edit({ ...current, features }, selected);
}
action("props", updateFeature, "change");
action("mode", updateFeature, "change");
function add(f) {
  change(
    { ...current, features: [...current.features, f] },
    current.features.length,
  );
}
action("duplicate", () => {
  const f = current.features[selected];
  add({ ...f, x: f.x + f.w });
});
action("remove", () =>
  change({
    ...current,
    features: current.features.filter((_, i) => i !== selected),
  }),
);
for (const shape of shapes.slice(0, -2))
  button("shapes", shape, () => {
    const { box, min } = solid(current),
      op = $("operation").value;
    const f = {
      ...feature(shape, op),
      w: box.w * 0.3,
      d: box.d * 0.3,
      h: op === "Join" ? box.h * 0.7 : box.h + 2,
      z: min[2] + (op === "Join" ? box.h * 0.7 : -1),
    };
    if (
      op === "Join" &&
      !current.blank &&
      ["Tray", "Ring", "Sleeve", "Cover"].includes(current.kind)
    )
      f.x = current.w / 2;
    add(f);
  });
const examples = {
  "Desk caddy": [152, 94, 37, 3],
  Organizer: [120, 80, 24, 2],
  "Ventilated tray": [100, 66, 21, 2],
  "Cable comb": [110, 25, 5, 2],
  "Round bin": [72, 72, 55, 2],
  Bezel: [105, 62, 6, 5],
  Knob: [38, 38, 24, 2],
  Tray: [98, 64, 22, 2],
  Plate: [96, 60, 4, 1],
  Ring: [60, 60, 10, 4],
  Sleeve: [54, 36, 24, 3],
  Disc: [72, 72, 4, 1],
  Cover: [80, 40, 12, 2],
};
for (const [name, sizes] of Object.entries(examples))
  button("presets", name, () => change(preset(name, ...sizes)));
action("generate", () => {
  const { name, sizes, assumed } = brief($("prompt").value, examples);
  change(preset(name, ...sizes));
  msg(
    "Suggested " +
      name +
      (assumed.length ? " · default " + assumed.join(", ") : "") +
      " · review dimensions.",
  );
});
function replaceWith(f) {
  change({
    kind: "Plate",
    w: f.w,
    d: f.d,
    h: f.h,
    t: 1,
    blank: true,
    features: [f],
  });
  switchTo("model");
}
action(
  "importSTL",
  async () => {
    const file = $("importSTL").files[0];
    if (file.size > 8000000) throw Error("STL exceeds 8 MB.");
    replaceWith(importSTL(await file.arrayBuffer()));
  },
  "change",
);
action("trace", () => {
  if (points.length < 2 || distance(...points) < 5)
    throw Error("Set two ruler points at least five pixels apart.");
  points = points.slice(0, 2);
  tracing = true;
  annotate();
});
action("backPoint", () => {
  if (points.length > (tracing ? 2 : 0)) points.pop();
  annotate();
});
action("extrude", () => {
  if (!tracing || points.length < 5)
    throw Error("Trace three or more outline points.");
  const scale = $("scale").valueAsNumber / distance(...points),
    p = points.slice(2);
  const xs = p.map((v) => v.x),
    ys = p.map((v) => v.y),
    l = Math.min(...xs),
    r = Math.max(...xs),
    t = Math.min(...ys),
    b = Math.max(...ys);
  let path = p.map((v) => [(v.x - l) / (r - l), (b - v.y) / (b - t)]);
  if (
    path.reduce(
      (sum, [x, y], i) =>
        sum +
        x * path[(i + 1) % path.length][1] -
        y * path[(i + 1) % path.length][0],
      0,
    ) < 0
  )
    path.reverse();
  replaceWith({
    ...feature("Sketch"),
    w: (r - l) * scale,
    d: (b - t) * scale,
    h: $("thick").valueAsNumber,
    path,
  });
});
function shifted(model, x, y, z, color, overlay = false) {
  return {
    vertices: model.vertices.map(([u, v, w]) => [x + u, y + v, z + w]),
    faces: model.faces,
    color,
    overlay,
  };
}
function render() {
  const measuring = tab === "mediaPanel" && !photo.hidden;
  $("referenceStage").hidden = !measuring;
  $("stage").hidden = measuring;
  $("views").hidden = measuring;
  const s = solid(current),
    { w, d, h } = s.box,
    mm = (x) => Number(x.toFixed(2)),
    size = [w, d, h].map(mm).join(" × ") + " mm";
  $("metrics").textContent =
    size +
    "\n" +
    mm(s.volume / 1000) +
    " cm³ · " +
    mm(s.area / 100) +
    " cm²\n" +
    countLabel(s.pieces, "solid") +
    " · " +
    s.faces.length +
    " triangles";
  $("hint").textContent =
    s.pieces > 1
      ? "Separate solids. Check their connections before printing."
      : "Closed solid · check dimensions and wall thickness.";
  const mass = (s.volume / 1000) * Number($("material").value);
  const cost = $("cost").valueAsNumber;
  $("estimate").textContent = !(cost >= 0)
    ? "Enter a nonnegative material cost per kg."
    : mm(mass) +
      " g · $" +
      ((mass * cost) / 1000).toFixed(2) +
      " each at 100% solid. Excludes supports.";
  $("readout").textContent = size;
  $("badge").textContent = tab === "layout" ? "Plate layout" : "Solid model";
  if (auto) {
    const { mw, md, mh, mc } = read(fitKeys),
      cover = $("purpose").value === "Cover";
    $("fitCheck").textContent = cover
      ? "Check the internal cavity on the actual trim."
      : "Opening minus part per side · " +
        mm((mw - w) / 2) +
        " × " +
        mm((md - d) / 2) +
        " mm\n" +
        (w + 2 * mc <= mw && d + 2 * mc <= md && h <= mh
          ? "Within entered bounds"
          : "Check the opening and clearance");
    if (showVehicle) {
      if (!vehicle()) {
        draw([]);
        $("readout").textContent = "Enter reference dimensions";
        return;
      }
      const { mx, my, mz } = read(mountKeys),
        car = vehicleData();
      const scene = attached
        ? [{ ...scaledMesh(attached, car), color: rgb($("paint").value) }]
        : coachwork(car, rgb($("paint").value), $("bodyStyle").value);
      scene[0].vehicle = true;
      $("badge").textContent = attached
        ? "Imported STL · scaled"
        : "Concept · estimated surfaces";
      if ([mx, my, mz].every(Number.isFinite))
        scene.push(shifted(s, mx, my, mz, [255, 132, 27], true));
      $("readout").textContent =
        car.L +
        " × " +
        car.W +
        " × " +
        car.H +
        " mm · accessory shown through body";
      draw(scene);
      return;
    }
  }
  if (tab === "layout" && queue.length) {
    try {
      const plate = arrangement()[displayPlate] || arrangement()[0],
        { X, Y } = read(bedKeys);
      const bed = mesh({ kind: "Plate", w: X, d: Y, h: 1, t: 1 });
      draw([
        shifted(bed, 0, 0, -1, [154, 170, 188]),
        ...plate.map((item, i) => ({
          ...placed(item),
          color: i % 2 ? [31, 166, 145] : [56, 122, 223],
        })),
      ]);
      $("readout").textContent =
        "Plate " + (displayPlate + 1) + " · " + plate.length + " parts";
      return;
    } catch {
      draw([]);
      $("readout").textContent = "Check build volume";
      return;
    }
  }
  draw([
    {
      ...s,
      color: partColor,
      finish: current.features.some((f) => f.shape === "STL") ? "scan" : null,
    },
  ]);
}
for (const id of ["material", "cost", "position", "fitDims", "purpose"])
  action(
    id,
    () => {
      if (id === "material" && tab === "layout") layout();
      render();
    },
    "input",
  );
action("assembly", () => {
  requireVehicle();
  const { mx, my, mz } = read(mountKeys);
  if (![mx, my, mz].every(Number.isFinite))
    throw Error("Supply all three placement offsets.");
  download(
    "vehicle-placement.3mf",
    threeMF([...vehicleObjects(), shifted(solid(current), mx, my, mz)]),
  );
});
action("pattern", () => {
  const n = $("repeat").valueAsNumber,
    step = $("pitch").valueAsNumber,
    key = $("axis").value,
    f = current.features[selected];
  if (!Number.isInteger(n) || n < 2 || n > 40 || !step)
    throw Error("Choose 2–40 instances and nonzero pitch.");
  change(
    {
      ...current,
      features: [
        ...current.features,
        ...Array.from({ length: n - 1 }, (_, i) => ({
          ...f,
          [key]: f[key] + step * (i + 1),
        })),
      ],
    },
    selected,
  );
});
action("locate", () => {
  requireVehicle();
  showVehicle = true;
  render();
});
action("focus", () => {
  showVehicle = false;
  render();
});
action("fit", () => {
  const { mw, md, mh, mc } = read(fitKeys);
  const name = $("purpose").value;
  if (kinds.includes(name)) change(fit(name, mw, md, mh, current.t, mc));
  else {
    const { w, d, h, t } = fit("Plate", mw, md, mh, current.t, mc);
    change(preset(name, w, d, h, t));
  }
});
action(
  "identity",
  () => {
    customVehicle();
    msg(
      "Vehicle name changed. Verify the dimensions and source for this vehicle.",
    );
    render();
  },
  "change",
);
action(
  "carDims",
  () => {
    customVehicle();
    $("source").value = "User edited";
    render();
  },
  "input",
);
action("carDims", loadMesh, "change");
action("lookup", async () => {
  const year = $("year").valueAsNumber,
    make = $("make").value.trim();
  if (
    !Number.isInteger(year) ||
    year < 1981 ||
    year > new Date().getFullYear() + 2 ||
    !make
  )
    throw Error("Check make and year.");
  options("models", []);
  const url =
    "https://vpic.nhtsa.dot.gov/api/vehicles/GetModelsForMakeYear/make/" +
    encodeURIComponent(make) +
    "/modelyear/" +
    year +
    "?format=json";
  const result = await fetch(url, {
    signal: AbortSignal.timeout(15000),
    referrerPolicy: "no-referrer",
  });
  const names = [
    ...new Set(
      (await result.json()).Results.map(
        (r) => year + " " + r.Make_Name + " " + r.Model_Name,
      ),
    ),
  ].sort();
  if (!names.length) throw Error("No matching models.");
  options("models", names);
});
action("choose", () => {
  if (!$("models").value) throw Error("Search for a model first.");
  customVehicle();
  catalog();
  $("identity").value = $("models").value;
});
function arrangement() {
  const { X, Y, Z, gap } = read(bedKeys),
    margin = $("margin").valueAsNumber;
  if (!Number.isFinite(margin) || margin < 0 || 2 * margin >= Math.min(X, Y))
    throw Error("Check edge margin.");
  if (queue.reduce((count, p) => count + solid(p).faces.length, 0) > 450000)
    throw Error(
      "Split this plate job into fewer copies or simplify the meshes.",
    );
  return pack(
    queue.map((p) => ({ ...solid(p).box, design: p })),
    [X - 2 * margin, Y - 2 * margin, Z],
    gap,
  ).map((plate) =>
    plate.map((p) => ({ ...p, x: p.x + margin, y: p.y + margin })),
  );
}
action(
  "margin",
  () => {
    layout();
    render();
  },
  "input",
);
action("fromPhoto", () => {
  switchTo("mediaPanel");
  $("media").focus();
});
action("nextPhoto", () => $("fromPhoto").click());
action("useFrame", () => {
  switchTo("create");
  $("create").querySelector("details").open = true;
  $("provider").value = "ollama";
  $("vision").checked = true;
  ($("prompt").value.trim() ? $("ollamaModel") : $("prompt")).focus();
  msg(
    "Selected frame ready. Check the vision model and description, then choose Generate with AI.",
  );
});
action("aiMode", () => {
  $("create").querySelector("details").open = true;
  ($("prompt").value.trim() ? $("provider") : $("prompt")).focus();
});
function placed({ x, y, part, rotate }) {
  const { vertices, faces } = solid(part.design);
  return {
    vertices: vertices.map(([a, b, c]) =>
      rotate ? [x + part.d - b, y + a, c] : [x + a, y + b, c],
    ),
    faces,
  };
}
function layout() {
  $("plateStats").textContent = "";
  $("queue").replaceChildren();
  $("plates").replaceChildren();
  $("all").hidden = true;
  if (!queue.length) {
    $("plates").textContent = "Add your current solid to arrange a plate.";
    return;
  }
  queue.forEach((p, i) => {
    const { w, d, h } = solid(p).box,
      row = document.createElement("div");
    row.textContent =
      i + 1 + " · " + [w, d, h].map((n) => +n.toFixed(2)).join(" × ");
    $("queue").append(row);
    button("queue", "Load copy", () => {
      change(p);
      switchTo("model");
    });
    button("queue", "Remove", () => {
      queue.splice(i, 1);
      displayPlate = 0;
      layout();
      render();
    });
  });
  try {
    const plates = arrangement();
    const total =
      (queue.reduce((v, p) => v + solid(p).volume, 0) / 1000) *
      Number($("material").value);
    $("plateStats").textContent =
      countLabel(plates.length, "plate") +
      " · " +
      countLabel(queue.length, "object") +
      " · " +
      total.toFixed(1) +
      " g solid";
    if (displayPlate >= plates.length) displayPlate = 0;
    plates.forEach((plate, i) => {
      button(
        "plates",
        "Plate " + (i + 1) + " · " + plate.length + " pcs",
        () => {
          displayPlate = i;
          layout();
          render();
        },
        displayPlate === i,
      );
      button("plates", "STL", () =>
        download("plate-" + (i + 1) + ".stl", stl(plate.map(placed))),
      );
      button("plates", "3MF", () =>
        download("plate-" + (i + 1) + ".3mf", threeMF(plate.map(placed))),
      );
    });
    $("all").hidden = false;
  } catch (e) {
    $("plates").textContent = e.message;
  }
}
action("stl", () => download("part-mm.stl", stl([solid(current)])));
action("mf", () => download("part.3mf", threeMF([solid(current)])));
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
  render();
});
action(
  "printer",
  () => {
    profile();
    render();
  },
  "change",
);
action(
  "bed",
  () => {
    $("printer").value = "Generic / custom";
    layout();
    render();
  },
  "input",
);
function project() {
  return {
    version: 2,
    finish: partColor,
    unit: "mm",
    physical_validation: false,
    part: current,
    queue,
    printer: $("printer").value,
    bed: read(bedKeys),
    margin: $("margin").valueAsNumber,
    material: $("material").value,
    cost: $("cost").valueAsNumber,
    vehicle: auto
      ? {
          identity: $("identity").value,
          source: $("source").value,
          ...vehicleData(),
          bodyStyle: $("bodyStyle").value,
          paint: $("paint").value,
          ...read(mountKeys),
          ...read(fitKeys),
          purpose: $("purpose").value,
        }
      : reference,
  };
}
function restore(data) {
  if (
    ![1, 2].includes(data.version) ||
    data.unit !== "mm" ||
    !Array.isArray(data.queue) ||
    data.queue.length > 100 ||
    !Object.hasOwn(profiles, data.printer)
  )
    throw Error("Expected a Franklin project.");
  const next = clean(data.part),
    parts = data.queue.map(clean),
    { X, Y, Z, gap } = data.bed;
  if (![X, Y, Z, gap].every(Number.isFinite))
    throw Error("Invalid printer dimensions.");
  if (
    Array.isArray(data.finish) &&
    data.finish.length === 3 &&
    data.finish.every((n) => Number.isInteger(n) && n >= 0 && n <= 255)
  )
    partColor = data.finish;
  reference = data.vehicle;
  if (auto && reference) {
    customVehicle();
    resetBody();
    for (const key of [
      "identity",
      "source",
      "purpose",
      "paint",
      "bodyStyle",
      ...Object.keys(carKeys),
      ...Object.keys(bodyKeys),
      ...Object.keys(mountKeys),
      ...Object.keys(fitKeys),
    ])
      if (Object.hasOwn(reference, key)) $(key).value = reference[key] ?? "";
    vehicle();
    loadMesh();
  }
  queue = parts;
  $("margin").value = Number.isFinite(data.margin) ? data.margin : 0;
  if (["1.24", "1.27", "1.04", "1.21"].includes(data.material))
    $("material").value = data.material;
  if (Number.isFinite(data.cost)) $("cost").value = data.cost;
  assign({ printer: data.printer, X, Y, Z, gap });
  change(next);
  layout();
  switchTo("model");
}
function serialize() {
  const json = JSON.stringify(project());
  if (new Blob([json]).size > 24000000)
    throw Error(
      "Project exceeds 24 MB. Save fewer copies or export the plates first.",
    );
  return json;
}
action("save", () => download("franklin.json", serialize()));
const versionPrefix = "franklin.parts.version.";
function versions() {
  $("saved").replaceChildren();
  for (const key of Object.keys(localStorage)
    .filter((k) => k.startsWith(versionPrefix))
    .sort()
    .reverse()) {
    const row = document.createElement("p");
    row.textContent = key.slice(versionPrefix.length);
    $("saved").append(row);
    button("saved", "Restore", () => {
      restore(JSON.parse(localStorage.getItem(key)));
      $("versions").close();
    });
    button("saved", "Delete", () => {
      if (confirm("Delete this local version?")) {
        localStorage.removeItem(key);
        versions();
      }
    });
  }
}
action("library", () => {
  versions();
  $("versions").showModal();
});
action("snapshot", () => {
  const name = $("versionName").value.trim() || $("title").textContent;
  try {
    localStorage.setItem(
      versionPrefix + new Date().toISOString() + " · " + name,
      serialize(),
    );
    versions();
    $("versionStatus").textContent = "Saved locally.";
  } catch {
    $("versionStatus").textContent =
      "Browser storage unavailable or full. Use Save project.";
  }
});
action(
  "open",
  async () => {
    const file = $("open").files[0];
    if (file.size > 24000000) throw Error("Project exceeds 24 MB.");
    restore(JSON.parse(await file.text()));
  },
  "change",
);
action("send", () => {
  if (auto) {
    sessionStorage.setItem(
      "franklin-part",
      JSON.stringify({ ...project(), queue: [current] }),
    );
    location.href = "/print?from=auto";
    return;
  }
  const n = $("copies").valueAsNumber;
  if (!Number.isInteger(n) || n < 1 || queue.length + n > 100)
    throw Error("Use up to 100 objects.");
  queue.push(...Array(n).fill(current));
  switchTo("layout");
});
msg("");
profile();
if (auto) catalog();
change(
  auto
    ? preset("Organizer", 120, 80, 24, 2)
    : preset("Desk caddy", 152, 94, 37, 3),
);
switchTo(auto ? "vehicle" : "create");
if (!auto && new URLSearchParams(location.search).get("from") === "auto") {
  try {
    restore(JSON.parse(sessionStorage.getItem("franklin-part")));
    switchTo("layout");
    msg(
      "Imported " +
        (reference?.identity || "Auto") +
        " accessory on a build plate. Check fit and printer size before export.",
    );
  } catch (e) {
    msg("Open an Auto project in this tab. " + e.message);
  }
}
