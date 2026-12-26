// SPDX-License-Identifier: Apache-2.0
// The viewer. The place file lives in this page: every change is sent to the local server to be worked out again, and nothing is stored there.
(() => {
  "use strict";
  const h = (tag, attrs = {}, ...kids) => {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs)) {
      if (value === false || value == null) continue;
      if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else if (name === "style") for (const [key, v] of Object.entries(value)) node.style.setProperty(key, v);
      else node.setAttribute(name, value === true ? "" : value);
    }
    node.append(...kids.flat(3).filter((kid) => kid !== false && kid != null)); return node;
  };
  const byId = (id) => document.getElementById(id), stage = byId("stage"), side = byId("side"), svgNS = "http://www.w3.org/2000/svg";
  const ICONS = {
    supply: "M12 3v18M5 7h14M7 12h10", panel: "M5 3h14v18H5zM9 8h6M9 12h6M9 16h6", light: "M8 14a6 6 0 1 1 8 0v3H8zM9 21h6", outlet: "M5 5h14v14H5zM10 10v3M14 10v3", appliance: "M6 3h12v18H6zM6 10h12M9 6v1",
    machine: "M4 20h16M6 20V9h7V4h4v16M13 13h4", server: "M4 5h16v5H4zM4 14h16v5H4zM8 7.5h0M8 16.5h0", charger: "M13 3 6 13h6l-1 8 7-11h-6z", battery: "M4 8h14v9H4zM21 11v3M8 11v3M12 11v3", alarm: "M12 4l9 16H3zM12 10v4M12 17v0", door: "M6 21V3h12v18M4 21h16M14 12v1", camera: "M3 7h12v10H3zM15 11l6-3v8l-6-3",
    main: "M4 14h16v5H4zM12 14V7M7 7h10", pump: "M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM12 12l4-4M19 19h3", heater: "M7 3h10v18H7zM12 9c2 3 2 5 0 6-2-1-2-3 0-6z", sink: "M4 12h16l-2 7H6zM12 12V5h4", toilet: "M7 3h10v7H7zM6 10h12l-3 7v4H9v-4z", shower: "M5 21V5h9v4M10 9h8M11 13v2M14 13v2M17 13v2", washer: "M5 3h14v18H5zM12 9a4 4 0 1 0 0 8 4 4 0 0 0 0-8z", tap: "M4 9h12v5h-3v-2H4zM9 9V5M6 5h6", waterfilter: "M12 3c4 6 6 8 6 12a6 6 0 0 1-12 0c0-4 2-6 6-12zM8 14h8", sprinkler: "M12 3v8M7 11h10M6 15v2M12 15v3M18 15v2",
    furnace: "M5 3h14v18H5zM12 8c4 5 3 8 0 9-3-1-4-4 0-9z", airhandler: "M3 6h18v12H3zM12 8a4 4 0 1 0 0 8M12 8v8", ac: "M3 5h18v14H3zM7 9h10M7 12h10M7 15h10", filter: "M4 4h16v16H4zM8 4v16M12 4v16M16 4v16", vent: "M4 6h16M4 10h16M4 14h16M4 18h16", thermostat: "M12 4v10M12 14a3 3 0 1 0 0 6 3 3 0 0 0 0-6M16 6h3M16 10h3", fan: "M12 12 6 5M12 12l8-3M12 12l-2 9", compressor: "M4 10h16v8H4zM8 10V5h6v5M6 18v3M18 18v3", gas: "M12 3c5 6 6 8 6 11a6 6 0 0 1-12 0c0-3 3-4 6-11z",
  };
  let data = null, layer = "all", chosen = null, hunt = null, changed = false, walking = null, turn = 0, examples = [], placing = null, keeps = false, guest = false, offline = false, level = null, walls = null, live = null;

  const say = (text) => { const box = byId("say"); box.textContent = text; clearTimeout(say.timer); say.timer = setTimeout(() => { box.textContent = ""; }, 6000); };
  // Other devices send the code that this computer shows. It is kept on the device.
  const home = ["localhost", "127.0.0.1"].includes(location.hostname), keep = { get: (key) => { try { return localStorage.getItem(key); } catch { return null; } }, set: (key, value) => { try { localStorage.setItem(key, value); } catch { /* private mode or full */ } } };
  // Tells one visitor's recording from another's at an open address. Nobody else can guess it.
  let visitor = keep.get("franklin-visitor"); if (!visitor) { visitor = [...crypto.getRandomValues(new Uint8Array(20))].map((one) => one.toString(16).padStart(2, "0")).join(""); keep.set("franklin-visitor", visitor); }
  const invited = new URLSearchParams(location.hash.slice(1)).get("code"); if (invited) { keep.set("franklin-code", invited); history.replaceState(null, "", location.pathname); }
  async function raw(path, how = {}) {
    let answer; try { answer = await fetch(path, { ...how, headers: { ...how.headers, "X-Franklin-Code": keep.get("franklin-code") || "", "X-Franklin-Visitor": visitor } }); } catch { throw Object.assign(new Error("The computer that runs this cannot be reached."), { away: true }); }
    if (answer.status === 401) { enter(); throw new Error("Enter the code that the computer shows."); }
    if (!answer.ok) throw new Error((await answer.json().catch(() => ({}))).error || "That did not work."); return answer;
  }
  const ask = async (path, body) => (await raw(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
  function enter() {
    if (byId("enter")) return; const code = h("input", { autocapitalize: "none", autocomplete: "off", spellcheck: "false", "aria-label": "Code", size: 16 });
    document.body.append(h("form", { id: "enter", class: "tool", onsubmit: (event) => { event.preventDefault(); keep.set("franklin-code", code.value.trim().toLowerCase()); location.reload(); } }, h("div", { class: "body" }, h("h2", {}, "Enter the code"), h("p", {}, "On the computer that runs Franklin Environments, select “Use a phone”. The code is shown there."), h("div", { class: "row fields" }, code, h("button", { class: "main" }, "Continue"))))); code.focus();
  }
  const guard = (act) => async (...all) => { try { await act(...all); } catch (error) { say(error.message); } };
  const parts = () => data.place.parts || [], part = (id) => parts().find((one) => one.id === id), room = (id) => data.place.rooms.find((one) => one.id === id);
  const layerOf = (one) => data.layers[one.kind], tone = (one) => ({ "--of": `var(--${layerOf(one)})` }), plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const day = (text) => new Date(`${text}T12:00`).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });

  // A place with several levels shows one at a time.
  const floors = () => data.levels || [], onto = (to) => { const at = floors().find((one) => one.level === to) || floors().find((one) => one.level === data.level); if (at) { level = at.level; data.drawing = at.drawing; } }, levelOf = (id) => room(id)?.level || 0;
  const visit = (id) => { if (floors().length && levelOf(id) !== level) onto(levelOf(id)); };
  function show(made, { fresh = false } = {}) { data = made; placing = null; if (fresh) { level = null; walls = null; live = null; } onto(level); if (walls) walls = {}; hear(); keep.set("franklin-last", JSON.stringify(made)); if (fresh) { chosen = null; hunt = null; changed = false; layer = "all"; } if (chosen && !part(chosen)) chosen = null; draw(); }
  // Requests can overlap. Only the newest one may change the page.
  const own = (place) => { if (guest) keep.set("franklin-own", JSON.stringify(place)); }; // A visitor's place stays on their own device.
  const change = guard(async (edit) => { const next = structuredClone(data.place); edit(next); const mine = ++turn, made = await ask("/api/view", next); if (mine !== turn) return; changed = true; own(made.place); show(made); });
  const swap = guard(async (work) => { if (changed && !confirm("Leave without saving your changes to this place?")) { draw(); return; } const mine = ++turn, made = await work(); if (mine !== turn || !made) return; show(made, { fresh: true }); if (made.unsaved) { changed = true; drawTop(); } });
  const setPart = (id, values) => change((place) => { const one = place.parts.find((other) => other.id === id); for (const [key, value] of Object.entries(values)) if (value == null) delete one[key]; else one[key] = value; });

  function give(blob, name) { const link = h("a", { href: URL.createObjectURL(blob), download: name }); link.click(); setTimeout(() => URL.revokeObjectURL(link.href), 60000); }
  const slug = (text) => text.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "place";
  const engine = () => { const { rooms, real } = structuredClone(data.drawing); rooms.real = real; return rooms; }, tall = () => [...floors()].sort((a, b) => (b.level === data.level) - (a.level === data.level)).map((one) => { const { rooms, rows, real, origin } = structuredClone(one.drawing); rooms.real = real; return { rooms, rows, real, origin, name: one.name, y: one.y, first: `level${one.level}`.replace("-", "b") }; });
  const savePlace = () => { give(new Blob([`${JSON.stringify(data.place, null, 1)}\n`], { type: "application/json" }), `${slug(data.place.name)}.json`); changed = false; };
  const saveSim = guard(async () => {
    say("Making the simulator file. This can take a minute."); await new Promise((done) => setTimeout(done, 60));
    const { rooms, rows, real, origin } = structuredClone(data.drawing); rooms.real = real; const made = await window.houseSim.tall(floors().length ? tall() : [{ rooms, rows, real, origin, y: 0 }]);
    give(made.blob, `${slug(data.place.name)}-simulator.zip`); say(`Saved: ${plural(made.doors, "door")}, ${plural(made.drawers, "drawer")}, ${plural(made.loose, "loose thing")}, ${(made.blob.size / 1e6).toFixed(1)} MB`);
  });

  // A scan is read in this page by the same code Franklin Home uses, and becomes a place file.
  const readScan = (file) => new Promise((done, fail) => {
    const worker = new Worker("/scan-read.js"), end = (act) => { worker.terminate(); act(); };
    worker.onerror = () => end(() => fail(new Error("This scan could not be read.")));
    worker.onmessage = ({ data: note }) => { if (note.failed) end(() => fail(new Error(note.failed))); else if (note.done) end(() => done(note.done.reading)); else if (note.words) say(`${note.words}…`); };
    file.arrayBuffer().then((bytes) => worker.postMessage({ name: file.name, bytes, options: {} }, [bytes]), fail);
  });
  function placeFrom(reading, name) {
    const pick = (item, keys) => Object.fromEntries(keys.filter((key) => item[key] != null).map((key) => [key, item[key]])), ids = [];
    for (const one of reading.rooms) { const base = slug(one.name); let id = base; for (let n = 2; ids.includes(id); n += 1) id = `${base}-${n}`; ids.push(id); }
    return { schema: "franklin.environments.place.v1", name: name.replace(/\.[^.]+$/, "").slice(0, 80) || "Scanned place", ceiling_m: reading.height,
      source: `Read from the scan ${name}`.slice(0, 200) + ". Room names, doors and furniture were recognized by software and are estimates until someone checks them.",
      rooms: reading.rooms.map((one, i) => ({ id: ids[i], name: one.name, use: window.housePlan.sort(one.name), box: [one.x0, one.z0, one.x1 - one.x0, one.z1 - one.z0], scanned: true })),
      openings: reading.openings.map((one) => ({ ...pick(one, ["axis", "c", "a", "b", "y0", "y1", "kind", "state", "hinge", "swing"]), ...(one.into ? { into: one.into > 0 ? 1 : -1 } : {}) })),
      things: reading.things.map((one) => ({ ...pick(one, ["kind", "x", "z", "y", "w", "d", "h", "turn", "on", "hung", "back"]), room: ids[one.room], ...(one.tone ? { tone: one.tone.map(Math.round) } : {}) })) };
  }
  const openFile = (file) => file && swap(async () => {
    const scanned = !/\.json$/i.test(file.name); let made = null, unsaved = false;
    if (!scanned) { try { made = JSON.parse(await file.text()); } catch { throw new Error("This file is not a place file."); } }
    if (scanned || !String(made?.schema || "").startsWith("franklin.environments.")) { made = placeFrom(await readScan(file), file.name); unsaved = true; }
    return { ...(await ask("/api/view", made)), unsaved };
  });

  function drawTop() {
    const files = h("input", { type: "file", accept: ".json,.glb,.obj,.ply,.xyz,.las,.pts,.txt", onchange: (event) => { openFile(event.target.files[0]); event.target.value = ""; } });
    byId("top").replaceChildren(...[h("b", {}, "Franklin Environments"),
      h("select", { "aria-label": "Example places", onchange: (event) => { const id = event.target.value; if (id) swap(() => ask(`/api/examples/${id}`)); } },
        h("option", { value: "" }, "Examples"), examples.map((one) => h("option", { value: one.id, selected: one.name === data.place.name }, one.name))),
      h("label", { class: "file", title: "A place file, or a 3D scan: GLB, OBJ, PLY, XYZ, LAS or a RoomPlan room file. It is read on this computer." }, "Open a place or scan", files),
      h("button", { class: "main", onclick: recorder.open }, "Record rooms"), h("button", { onclick: () => capture.open() }, "Step by step"), home && h("button", { onclick: capture.phone }, "Use a phone"),
      h("span", { class: "gap" }), changed && h("span", { class: "soft" }, "Changes not saved"), changed && keeps && h("button", { onclick: guard(async () => { await ask("/api/place", data.place); changed = false; drawTop(); say("Saved on the computer."); }) }, "Save"),
      h("button", { onclick: () => { savePlace(); drawTop(); } }, "Save place file"), h("button", { onclick: saveSim, title: "A MuJoCo scene with solid walls, doors and drawers that move, and typical weights" }, "Save for robot simulator")].filter(Boolean));
  }

  const spot = (one, view) => { const { box } = data.drawing.rooms.find((other) => other.id === one.room); return view.at(box[0] + (box[2] * one.at[0]) / 100, box[1] + (box[3] * one.at[1]) / 100, one.kind === "light" ? 1.6 : .7); };
  // Breakers sit inside their panel, so the plan shows the panel.
  const shown = (id) => { const one = part(id); return one.kind !== "breaker" ? id : (one.fed_by || []).map(shown).find(Boolean) ?? null; };
  function drawStage() {
    const { drawing, report } = data, { rows, real } = drawing, tools = h("div", { class: "bar" }, h("h1", {}, data.place.name),
      floors().length > 1 && h("span", { class: "levels", role: "group", "aria-label": "Level" }, floors().map((one) => h("button", { "aria-pressed": String(one.level === level), onclick: () => { onto(one.level); if (walls) walls = {}; if (chosen && levelOf(part(chosen).room) !== level) chosen = null; draw(); } }, one.name))),
      [["all", "Everything"], ["power", "Power"], ["water", "Water"], ["air", "Air"]].map(([id, words]) => h("button", { "aria-pressed": String(layer === id), onclick: () => { layer = id; walls = null; draw(); } }, id !== "all" && h("span", { class: "dot", style: { "--of": `var(--${id})` } }), words)),
      h("span", { class: "gap" }), h("button", { "aria-pressed": String(Boolean(hunt)), onclick: () => { walls = null; hunt = hunt ? null : { failed: [], working: [], answer: null }; chosen = null; draw(); } }, "Find a fault"), window.house && h("button", { class: "main", onclick: () => walk() }, "Walk around"));
    if (!window.house) { stage.replaceChildren(tools, h("p", {}, "This browser cannot draw the place in 3D (it has no WebGL 2). The list beside this still works.")); return; }
    const view = window.house.above(rows, real), plan = h("div", { class: "plan", style: { "aspect-ratio": String(view.ratio), "--ratio": String(view.ratio) } }), wide = Math.min(innerWidth - (innerWidth > 900 ? 404 : 32), (innerHeight - 130) * view.ratio);
    plan.append(window.house.home(engine(), rows, Math.max(320, Math.round(innerWidth > 900 ? wide : innerWidth - 32))));
    const names = [];
    for (const one of drawing.rooms) { const [x, y, w, d] = one.box, [left, top] = view.at(x + w / 2, y + d - .25, one.use === "yard" ? 0 : 1); names.push({ at: [left, top - (11 / (wide / view.ratio)) * 100], half: ((one.name.length * 3.4 + 26) / wide) * 100 }); plan.append(h("span", { class: "name", style: { left: `${left}%`, top: `${top}%` } }, one.name)); }
    const here = new Set(drawing.rooms.map((one) => one.id)), marks = (walls ? [] : parts()).filter((one) => one.kind !== "breaker" && here.has(one.room)).map((one) => ({ one, at: spot(one, view) })), gap = [(30 / wide) * 100, (30 / (wide / view.ratio)) * 100];
    // Marks that would cover each other are pushed apart.
    for (let n = 0; n < 60; n += 1) { let moved = false; for (let i = 0; i < marks.length; i += 1) for (let j = i + 1; j < marks.length; j += 1) { const a = marks[i].at, b = marks[j].at, dx = b[0] - a[0], dy = b[1] - a[1], ox = gap[0] - Math.abs(dx), oy = gap[1] - Math.abs(dy); if (ox <= .01 || oy <= .01) continue; moved = true; const k = ox / gap[0] < oy / gap[1] ? 0 : 1, push = ((k ? oy : ox) / 2) * ((k ? dy : dx) < 0 ? -1 : 1); a[k] -= push; b[k] += push; } 
      // Room names stay where they are, and marks step above them, which keeps them in their room.
      for (const { at } of marks) for (const name of names) { const dy = at[1] - name.at[1], near = gap[1] * .92 - Math.abs(dy); if (near > .01 && Math.abs(at[0] - name.at[0]) < name.half) { at[1] = name.at[1] - gap[1] * .93; moved = true; } }
      if (!moved) break; }
    for (const { at } of marks) { at[0] = Math.min(100 - gap[0] / 2, Math.max(gap[0] / 2, at[0])); at[1] = Math.min(100 - gap[1] / 2, Math.max(gap[1] / 2, at[1])); }
    const where = new Map(marks.map(({ one, at }) => [one.id, at])), links = document.createElementNS(svgNS, "svg"); links.setAttribute("class", "links"); links.setAttribute("viewBox", "0 0 100 100"); links.setAttribute("preserveAspectRatio", "none");
    const need = chosen ? new Set(report.needs[chosen]) : null, feed = chosen ? new Set(report.feeds[chosen]) : null, near = chosen && new Set([chosen, ...need, ...feed].map(shown));
    if (chosen) for (const group of ["to", "from"]) for (const id of group === "to" ? [chosen, ...feed] : [chosen, ...need]) for (const other of part(id).fed_by || []) {
      if (group === "to" ? other !== chosen && !feed.has(other) : false) continue;
      const a = where.get(shown(other)), b = where.get(shown(id)); if (!a || !b || a === b) continue;
      for (const kind of ["under", group]) { const path = document.createElementNS(svgNS, "path"); path.setAttribute("class", kind); path.setAttribute("d", `M${a[0]} ${a[1]}H${b[0]}V${b[1]}`); links.append(path); }
    }
    plan.append(links);
    for (const { one, at } of marks) {
      const cause = report.stopped[one.id], icon = document.createElementNS(svgNS, "svg"), path = document.createElementNS(svgNS, "path"); icon.setAttribute("viewBox", "0 0 24 24"); path.setAttribute("d", ICONS[one.kind]); icon.append(path);
      const look = hunt ? (hunt.failed.includes(one.id) ? " bad" : hunt.working.includes(one.id) ? " fine" : "") : `${cause === one.id ? " bad" : cause ? " dead" : ""}${shown(chosen ?? one.id) === one.id && chosen ? " chosen" : ""}`;
      const faint = (layer !== "all" && layerOf(one) !== layer) || (near && !near.has(one.id));
      plan.append(h("button", { class: `mark${look}${faint ? " faint" : ""}`, style: { left: `${at[0]}%`, top: `${at[1]}%`, ...tone(one) }, title: one.name, "aria-label": `${one.name}${cause ? ", stopped" : ""}`, onclick: () => { if (!placing) pick(one.id); } }, icon));
    }
    plan.addEventListener("click", (event) => {
      if (placing) { const at = plan.getBoundingClientRect(), high = placing.kind === "light" ? 1.6 : .7, [x, y] = view.from(((event.clientX - at.left) / at.width) * 100, ((event.clientY - at.top) / at.height) * 100, high), inside = drawing.rooms.find(({ box, outline }) => (outline ? within(outline, x * real.unit, y * real.unit) : x >= box[0] && x <= box[0] + box[2] && y >= box[1] && y <= box[1] + box[3])); if (!inside) { say("Select a spot inside a room."); return; } const [l, tp, w, d] = inside.box; placed(inside.id, [((x - l) / w) * 100, ((y - tp) / d) * 100].map((v) => Math.round(v * 10) / 10)); return; }
      if (!event.target.closest(".mark") && chosen) { chosen = null; draw(); } });
    if (walls) wallLines(plan, view);
    plan.classList.toggle("placing", Boolean(placing));
    stage.replaceChildren(tools, plan);
  }
  const within = (ring, x, y) => { let inside = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) { const [a, b] = ring[i], [c, d] = ring[j]; if (b > y !== d > y && x < ((c - a) * (y - b)) / (d - b) + a) inside = !inside; } return inside; };

  // Moving a wall: drag its line, or type how far.
  const sideNames = (line) => { const names = line.rooms.map((id) => room(id).name); return names.length > 1 ? `Between ${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : `Outer wall of ${names[0]}`; }, sameLine = (a, b) => a && b && a.axis === b.axis && a.c === b.c && a.a === b.a;
  const shift = guard(async (line, by) => { if (!line || !Number.isFinite(by) || Math.abs(by) < .005) { draw(); return; } const mine = ++turn; let made; try { made = await ask("/api/wall", { place: data.place, level: line.level, axis: line.axis, c: line.c, at: (line.a + line.b) / 2, to: line.c + by }); } catch (error) { draw(); throw error; } if (mine !== turn) return; changed = true; own(made.place); show(made); const now = data.walls.filter((one) => one.axis === line.axis && one.level === line.level).sort((a, b) => Math.abs(a.c - line.c - by) + Math.abs(a.a - line.a) - Math.abs(b.c - line.c - by) - Math.abs(b.a - line.a))[0]; walls = { line: now }; draw(); });
  function wallLines(plan, view) {
    const { origin: [left, top], real: { unit } } = data.drawing;
    for (const line of data.walls.filter((one) => one.level === (level ?? data.level))) {
      const upright = line.axis === "x", at = (c) => (upright ? [view.at((c - left) / unit, (line.a - top) / unit, 2.7), view.at((c - left) / unit, (line.b - top) / unit, 2.7)] : [view.at((line.a - left) / unit, (c - top) / unit, 2.7), view.at((line.b - left) / unit, (c - top) / unit, 2.7)]);
      const put = (node, c) => { const [a, b] = at(c); node.style.left = `${a[0]}%`; node.style.top = `${a[1]}%`; node.style[upright ? "height" : "width"] = `${upright ? b[1] - a[1] : b[0] - a[0]}%`; }, k = upright ? 0 : 1; let from = null, by = 0;
      const metre = Math.abs(at(line.c + 1)[0][k] - at(line.c)[0][k]) / 100;
      const node = h("button", { class: `wall ${upright ? "up" : "flat"}${sameLine(walls.line, line) ? " chosen" : ""}`, "aria-label": sideNames(line), title: sideNames(line), onclick: () => { walls = { line }; draw(); },
        onpointerdown: (event) => { from = upright ? event.clientX : event.clientY; by = 0; node.setPointerCapture(event.pointerId); },
        onpointermove: (event) => { if (from == null) return; const box = plan.getBoundingClientRect(); by = Math.round((((upright ? event.clientX : event.clientY) - from) / (upright ? box.width : box.height) / metre) * 100) / 100; put(node, line.c + by); node.dataset.by = by ? `${by > 0 ? "+" : "−"}${Math.abs(by).toFixed(2)} m` : ""; },
        onpointercancel: () => { from = null; draw(); }, onpointerup: () => { if (from == null) return; from = null; if (Math.abs(by) >= .02) shift(line, by); } });
      put(node, line.c); plan.append(node);
    }
  }
  function moving() {
    const { line } = walls, far = h("input", { type: "number", step: .01, value: .1, "aria-label": "How far, in metres" }), ways = line?.axis === "x" ? [["Left", -1], ["Right", 1]] : [["Up", -1], ["Down", 1]];
    return [h("h2", {}, "Move walls"), line ? [h("p", {}, sideNames(line)), h("div", { class: "row fields" }, h("label", {}, "How far (m)", far), ways.map(([words, sign]) => h("button", { onclick: () => shift(line, sign * Number(far.value)) }, words))), h("ul", {}, line.rooms.map((id) => { const [, , w, d] = room(id).box; return h("li", {}, h("p", {}, room(id).name, h("small", { class: "soft" }, ` ${w.toFixed(2)} × ${d.toFixed(2)} m`))); }))] : h("p", {}, "Drag a wall on the plan, or select it to type how far it moves."),
      h("p", { class: "soft" }, "Doors, windows and what hangs on the wall move with it. Everything else stays where it is."), h("div", { class: "row" }, h("button", { class: "main", onclick: () => { walls = null; draw(); } }, "Done"))];
  }

  function pick(id) {
    if (id && !part(id)) return;
    visit(part(id).room);
    if (!hunt) { chosen = chosen === id ? null : id; draw(); return; }
    const { failed, working } = hunt, drop = (list) => { const i = list.indexOf(id); if (i >= 0) list.splice(i, 1); return i >= 0; };
    if (drop(failed)) working.push(id); else if (!drop(working)) failed.push(id); seek();
  }
  const seek = guard(async () => { const mine = hunt; mine.answer = null; const count = (mine.count = (mine.count || 0) + 1); draw(); if (!mine.failed.length) return; const answer = await ask("/api/cause", { place: data.place, failed: mine.failed, working: mine.working }); if (hunt === mine && mine.count === count) { mine.answer = answer; draw(); } });

  const row = (id, note, bad) => { const one = part(id); return h("li", {}, h("button", { onclick: () => pick(id) }, h("span", { class: "dot", style: tone(one) }), h("span", {}, one.name), h("small", { class: bad ? "bad-text" : "" }, note ?? room(one.room).name))); };
  const list = (title, rows) => rows.length > 0 && [h("h3", {}, title), h("ul", {}, rows)];
  const gauge = (id, words, value, share, limit, bad) => h(id ? "button" : "div", { class: "gauge", onclick: id && (() => pick(id)) }, h("span", {}, words, h("em", { class: bad ? "bad-text" : "" }, value)), h("i", { class: limit ? "" : "free", style: { "--share": String(share ?? 0), "--limit": String(limit), ...(bad ? { "--shade": "var(--bad)" } : {}) } }));
  const circuit = (one) => gauge(one.breaker, part(one.breaker).name.replace(/ breaker$/, ""), one.share == null ? "facts missing" : one.missing.length && !one.amps ? "load not recorded" : `${one.missing.length ? "at least " : ""}${one.amps.toFixed(1)} of ${part(one.breaker).rating_a} A`, one.share, .8, one.verdict === "over" || one.verdict === "high");
  const flow = (v) => `${(v * 3600).toFixed(0)} m³/h`;
  function air(one) {
    if (one.verdict === "rules") return [h("p", {}, "Airflow is worked out by Franklin Classical, whose rules must be read first."), h("button", { onclick: rules }, "Read the rules")];
    const most = one.clean.flow_m3_s, bar = (words, v, guess) => gauge(one.filter, words, `${guess ? "about " : ""}${flow(v)}`, v / most, (one.needs_m3_s || 0) / most, one.needs_m3_s && v < one.needs_m3_s);
    return [h("p", { class: "soft" }, one.name, one.needs_m3_s && `, needs ${flow(one.needs_m3_s)}`), bar("New filter", most), one.now && bar("Today, estimated", one.now.flow_m3_s, true), bar("Filter due for change", one.due.flow_m3_s)];
  }
  // Water: what is left of the pressure at each outlet while it runs.
  const outlet = (one) => { const name = part(one.outlet).name, hot = one.by.map(part).find((other) => other.kind === "heater"), words = data.report.water.filter((other) => other.outlet === one.outlet).length > 1 ? `${name}, ${hot ? "hot" : "cold"}` : name; const bad = one.verdict === "low" || one.verdict === "short", most = Math.max(one.still_kpa || 0, one.needs_kpa || 0, 1); return one.kpa == null ? gauge(one.outlet, words, "facts missing", 0, 0) : gauge(one.outlet, words, `${one.kpa < 0 ? "no flow" : `${Math.round(one.kpa)} kPa`}${one.needs_kpa ? `, needs ${Math.round(one.needs_kpa)}` : ""}`, Math.max(0, one.kpa) / most, (one.needs_kpa || 0) / most, bad); };
  const piping = (one) => [h("h3", {}, "Pressure while it runs, with the line at what it needs"), outlet(one), one.pipes.length > 0 && h("p", { class: "soft" }, one.pipes.map((pipe) => `${part(pipe.part).name}: loses ${pipe.drop_kpa.toFixed(1)} kPa at ${pipe.velocity_m_s.toFixed(1)} m/s`).join(". "), "."), one.missing.length > 0 && h("p", { class: "soft" }, "Missing: ", h("code", {}, one.missing.join(", "))), one.not_counted.length > 0 && h("p", { class: "soft" }, `The pressure lost inside ${one.not_counted.map((id) => part(id).name).join(", ")} is not known and not counted.`)];
  const SHELL = [["inside_c", "Inside (°C)"], ["outside_c", "Outside (°C)"], ["wall_u", "Walls (W/m²K)"], ["window_u", "Windows (W/m²K)"], ["door_u", "Doors (W/m²K)"], ["roof_u", "Roof (W/m²K)"], ["floor_u", "Floor (W/m²K)"], ["ground_c", "Ground (°C)"], ["air_changes_h", "Air changes per hour"]];
  function heat() {
    const { report: { heat: found }, place } = data, most = found ? Math.max(1, ...found.rooms.map((one) => one.watts || 0)) : 1, form = {};
    return [h("h3", {}, "Heat loss"), found && [h("p", {}, found.watts == null ? "Too little is known to say." : `${found.at_least ? "At least " : ""}${Math.round(found.watts)} W, with ${place.shell.inside_c} °C inside and ${place.shell.outside_c} °C outside`), found.rooms.filter((one) => one.watts != null).sort((a, b) => b.watts - a.watts).map((one) => { const [why] = Object.entries(one.by).sort((a, b) => b[1] - a[1])[0] || [""]; return gauge(null, room(one.room).name, `${Math.round(one.watts)} W${why ? `, most by ${why}` : ""}`, one.watts / most, 0); })],
      h("details", {}, h("summary", {}, found ? "What keeps the heat in" : "Add what keeps the heat in"), h("form", { class: "fields", onsubmit: (event) => { event.preventDefault(); change((next) => { const made = {}; for (const [key] of SHELL) if (form[key].value !== "") made[key] = Number(form[key].value); if (Object.keys(made).length) next.shell = made; else delete next.shell; }); } }, SHELL.map(([key, words]) => h("label", {}, words, (form[key] = h("input", { type: "number", step: "any", value: place.shell?.[key] ?? "", placeholder: "not known" })))), h("div", { class: "row" }, h("button", { class: "main" }, "Save"))))];
  }
  // Sensors: only this computer's own place has readings, and only its owner sees them.
  const hear = async () => { if (guest || offline || !data?.place.sensors?.length) return; try { const told = await ask("/api/readings"); const before = JSON.stringify(live); live = told.place === data.place.name ? told.readings : null; if (JSON.stringify(live) !== before && !walking && !side.contains(document.activeElement)) drawSide(); } catch { /* shown as it was */ } };
  setInterval(() => { if (!document.hidden) hear(); }, 15000);
  const ago = (s) => (s < 90 ? "now" : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} days ago`), worry = (one) => ["alarm", "low", "high"].includes(one.last_state);
  const said = (one) => (one.state === "never" ? "no reading yet" : `${{ leak: one.value ? "leak" : "dry", smoke: one.value ? "smoke" : "no smoke", motion: one.value ? "someone moved" : "still" }[one.measures] ?? (typeof one.value === "number" ? `${Math.round(one.value * 10) / 10} ${one.unit}` : one.value)}${one.last_state === "low" ? ", too low" : one.last_state === "high" ? ", too high" : ""}, ${one.state === "late" ? "last heard " : ""}${ago(one.age_s)}`);
  const sensed = (rows) => rows.length > 0 && [h("h3", {}, "Sensors"), h("ul", {}, rows.map((one) => h("li", {}, h("button", { onclick: () => one.part && pick(one.part) }, h("span", {}, one.name), h("small", { class: worry(one) || one.state === "late" ? "bad-text" : "" }, said(one))))))];
  const rules = guard(async () => { const text = await ask("/api/rules"); side.replaceChildren(h("h2", {}, "Franklin's operating rules"), h("pre", {}, text.instructions), h("div", { class: "row" }, h("button", { class: "main", onclick: guard(async () => { await ask("/api/rules", { version: text.version, content_sha256: text.content_sha256 }); show(await ask("/api/view", data.place)); }) }, "I have read them"), h("button", { onclick: draw }, "Not now"))); });

  function overview() {
    const { report } = data, stopped = Object.entries(report.stopped), soon = report.due.filter((one) => one.days == null || one.days <= 14);
    const late = (n) => (n == null ? "no date recorded" : n < 0 ? `${plural(-n, "day")} late` : n === 0 ? "due today" : `in ${plural(n, "day")}`);
    const needs = [...stopped.filter(([id, cause]) => id === cause).map(([id]) => row(id, part(id).state === "off" ? "turned off" : "not working", true)), ...soon.map((one) => row(one.part, late(one.days), one.days < 0)),
      ...report.circuits.filter((one) => one.verdict === "over").map((one) => row(one.breaker, "overloaded", true)), ...report.circuits.flatMap((one) => one.runs).filter((run) => run.verdict === "high").map((run) => row(run.part, `cable loses ${(run.drop_share * 100).toFixed(1)}%`)),
      ...report.water.filter((one) => one.verdict === "low" || one.verdict === "short").map((one) => row(one.outlet, "pressure too low", true)), ...(live || []).filter((one) => worry(one) || one.state === "late").map((one) => h("li", {}, h("button", { onclick: () => one.part && pick(one.part) }, h("span", {}, one.name), h("small", { class: "bad-text" }, said(one)))))];
    const knock = stopped.filter(([id, cause]) => id !== cause);
    return [h("h2", {}, needs.length ? "Needs attention" : "Nothing needs attention"), h("ul", {}, needs), list("Stopped because of these", knock.map(([id, cause]) => row(id, part(cause).name))),
      report.circuits.length > 0 && layer !== "water" && layer !== "air" && [h("h3", {}, "Circuits, with the line at 80% of the breaker"), report.circuits.map(circuit)],
      report.air.length > 0 && layer !== "water" && layer !== "power" && [h("h3", {}, "Air"), report.air.map(air)],
      report.water.length > 0 && layer !== "air" && layer !== "power" && [h("h3", {}, "Water pressure while running, with the line at what is needed"), report.water.map(outlet)],
      (layer === "air" || (layer === "all" && report.heat)) && heat(), live && layer === "all" && sensed(live),
      list(layer === "all" ? "All parts" : `All ${layer} parts`, parts().filter((one) => one.kind !== "breaker" && (layer === "all" || layerOf(one) === layer)).map((one) => row(one.id))),
      !parts().length && h("p", { class: "soft" }, "This place has no working parts recorded yet."),
      h("div", { class: "row" }, h("button", { onclick: () => { placing = { kind: "outlet" }; draw(); } }, "Add a part")), roomList(),
      h("details", {}, h("summary", {}, `Where this comes from${report.missing.length ? `, and ${plural(report.missing.length, "missing fact")}` : ""}`), h("p", {}, data.place.source), report.missing.length > 0 && h("p", {}, "Missing from the file: ", h("code", {}, report.missing.join(", "))), report.limits.map((one) => h("p", { class: "soft" }, one)))];
  }
  function one(id) {
    const it = part(id), { report } = data, cause = report.stopped[id], when = report.due.find((other) => other.part === id), load = report.circuits.find((other) => other.breaker === id), run = report.circuits.flatMap((other) => other.runs).find((other) => other.part === id), flowing = report.air.filter((other) => other.filter === id || data.place.air.find((s) => s.id === other.system).fan === id), today = new Date(), iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    const inside = it.kind === "panel" ? parts().filter((other) => other.kind === "breaker" && (other.fed_by || []).includes(id)) : [];
    return [h("div", { class: "row" }, h("button", { onclick: () => { chosen = null; draw(); } }, "Back")), h("h2", {}, it.name), h("p", { class: "soft" }, room(it.room).name, it.detail && `. ${it.detail}`),
      cause && h("p", { class: "bad-text" }, cause === id ? (it.state === "off" ? "Turned off" : "Not working") : `Stopped, because of ${part(cause).name}`),
      h("div", { class: "row" }, [["ok", "Works"], ["broken", "Not working"], ["off", "Turned off"]].map(([state, words]) => h("button", { "aria-pressed": String((it.state || "ok") === state), onclick: () => setPart(id, { state: state === "ok" ? null : state }) }, words))),
      when && h("p", {}, when.due ? `${when.days < 0 ? "Was due" : "Next due"} ${day(when.due)}. Last done ${day(it.serviced)}.` : "No service date is recorded."), when && h("button", { onclick: () => setPart(id, { serviced: iso }) }, "Done today"), edits(it),
      (it.watts != null || run) && h("p", {}, it.watts != null && `Draws ${it.watts} W. `, run?.evidence === "computed" && `Its ${it.run_m} m cable (AWG ${it.awg}) loses ${run.drop_v.toFixed(2)} V, ${(run.drop_share * 100).toFixed(1)}%${run.verdict === "high" ? ", more than the 3% usually advised" : ""}.`),
      load && [h("h3", {}, "Load, with the line at 80%"), circuit(load)], load?.missing.length > 0 && h("p", { class: "soft" }, "Missing: ", h("code", {}, load.missing.join(", "))),
      flowing.map(air), report.water.filter((other) => other.outlet === id).map(piping), live && sensed(live.filter((other) => other.part === id)),
      list("Breakers", inside.map((other) => { const c = report.circuits.find((x) => x.breaker === other.id); return row(other.id, c.share == null ? "facts missing" : `${Math.round(c.share * 100)}%`, c.verdict === "over" || c.verdict === "high"); })),
      list("Needs, nearest first", report.needs[id].map((other) => row(other, undefined, other in report.stopped))), list(`Stops with it (${report.feeds[id].length})`, inside.length ? [] : report.feeds[id].map((other) => row(other)))];
  }
  function hunting() {
    const { failed, working, answer } = hunt, name = (id) => part(id).name;
    return [h("h2", {}, "Find a fault"), h("p", {}, "Select everything that is not working. Select it again if it does work, which rules out what feeds it."),
      list("Not working", failed.map((id) => row(id, "select to change", true))), list("Working", working.map((id) => row(id, "select to clear"))),
      answer && [h("h3", {}, "What could explain it"), answer.suspects.length ? h("ul", {}, answer.suspects.map((id, i) => h("li", {}, h("button", { onclick: () => { hunt = null; chosen = id; draw(); } }, h("span", { class: "dot", style: tone(part(id)) }), name(id), h("small", {}, i ? "" : "look here first"))))) : h("p", {}, answer.note),
        answer.check_next.length > 0 && answer.suspects.length > 1 && [h("h3", {}, "Check next to narrow it down"), h("ul", {}, [...new Set(answer.check_next.map((one) => one.part))].map((id) => row(id, "does it work?")))]],
      h("h3", {}, "Parts"), h("ul", {}, parts().filter((other) => !failed.includes(other.id) && !working.includes(other.id) && other.kind !== "breaker").map((other) => row(other.id)))];
  }
  // Changing the place by hand. Every change goes through the same check as a file.
  const kinds = () => Object.keys(data.layers), title = (text) => text[0].toUpperCase() + text.slice(1);
  function placed(where, at) {
    const { id, kind } = placing; placing = null;
    if (id) { change((place) => { Object.assign(place.parts.find((other) => other.id === id), { room: where, at }); }); return; }
    let n = 1; while (part(`${kind}-${n}`)) n += 1; const fresh = `${kind}-${n}`, same = parts().filter((other) => other.kind === kind && other.room === where).length;
    chosen = fresh; change((place) => { place.parts = [...(place.parts || []), { id: fresh, name: `${room(where).name} ${kind}${same ? ` ${same + 1}` : ""}`.slice(0, 80), kind, room: where, at }]; });
  }
  const putting = () => [h("h2", {}, placing.id ? `Move ${part(placing.id).name}` : "Add a part"), !placing.id && h("div", { class: "fields" }, h("label", {}, "What it is", h("select", { onchange: (event) => { placing.kind = event.target.value; drawSide(); } }, kinds().map((kind) => h("option", { value: kind, selected: kind === placing.kind }, kind))))), h("p", {}, `Select ${placing.id ? "its new place" : `where the ${placing.kind} is`} on the plan.`), h("div", { class: "row" }, h("button", { onclick: () => { placing = null; draw(); } }, "Cancel"))];
  const NUMBERS = [["watts", "Draws (W)"], ["volts", "Voltage (V)"], ["rating_a", "Breaker rating (A)"], ["run_m", "Cable length, one way (m)"], ["awg", "Cable gauge (AWG)"], ["every_days", "Service every (days)"]];
  const WET = [["pressure_kpa", "Pressure here (kPa)"], ["flow_l_min", "Uses (L/min)"], ["needs_kpa", "Needs at least (kPa)"], ["height_m", "Height above its floor (m)"]], PIPE = [["length_m", "Pipe that feeds it, length (m)"], ["bore_mm", "Pipe, inside width (mm)"], ["roughness_mm", "Pipe roughness (mm), about 0.0015 for copper or plastic"]];
  function edits(it) {
    const fields = {}, field = (key, words, node) => { fields[key] = node; return h("label", {}, words, node); }, feeds = new Set(it.fed_by || []), below = new Set([it.id, ...data.report.feeds[it.id]]);
    const wet = layerOf(it) === "water";
    const feeding = parts().filter((other) => !below.has(other.id) && (layerOf(other) === layerOf(it) || feeds.has(other.id)));
    return h("details", {}, h("summary", {}, "Change this part"), h("form", { class: "fields", onsubmit: (event) => { event.preventDefault(); const values = { name: fields.name.value.trim(), kind: fields.kind.value, detail: fields.detail.value.trim() || null, fed_by: [...feeds] }; for (const [key] of NUMBERS) values[key] = fields[key].value === "" ? null : Number(fields[key].value); if (wet) { for (const [key] of WET) values[key] = fields[key].value === "" ? null : Number(fields[key].value); const pipe = { ...it.pipe }; for (const [key] of PIPE) if (fields[key].value === "") delete pipe[key]; else pipe[key] = Number(fields[key].value); values.pipe = PIPE.some(([key]) => key in pipe) ? pipe : null; } setPart(it.id, values); } },
      field("name", "Name", h("input", { value: it.name, maxlength: 80, required: true })), field("kind", "What it is", h("select", {}, kinds().map((kind) => h("option", { value: kind, selected: kind === it.kind }, kind)))), field("detail", "Notes", h("input", { value: it.detail || "", maxlength: 300 })),
      NUMBERS.map(([key, words]) => field(key, words, h("input", { type: "number", min: 0, step: key === "awg" || key === "every_days" ? 1 : "any", value: it[key] ?? "", placeholder: "not known" }))),
      wet && WET.map(([key, words]) => field(key, words, h("input", { type: "number", step: "any", value: it[key] ?? "", placeholder: "not known" }))), wet && PIPE.map(([key, words]) => field(key, words, h("input", { type: "number", min: 0, step: "any", value: it.pipe?.[key] ?? "", placeholder: "not known" }))),
      feeding.length > 0 && h("fieldset", {}, h("legend", {}, "Fed by"), feeding.map((other) => h("label", { class: "tick" }, h("input", { type: "checkbox", checked: feeds.has(other.id), onchange: (event) => { if (event.target.checked) feeds.add(other.id); else feeds.delete(other.id); } }), other.name))),
      h("div", { class: "row" }, h("button", { class: "main" }, "Save"), h("button", { type: "button", onclick: () => { placing = { id: it.id, kind: it.kind }; draw(); } }, "Move"),
        h("button", { type: "button", onclick: () => { if ((data.place.air || []).some((one) => one.fan === it.id || one.filter === it.id)) { say("An air system in this place uses this part. Change that in the place file first."); return; } if (confirm(`Remove ${it.name}?`)) change((place) => { place.parts = place.parts.filter((other) => other.id !== it.id); for (const other of place.parts) if (other.fed_by) other.fed_by = other.fed_by.filter((id) => id !== it.id); }); } }, "Remove"))));
  }
  const USES = ["living", "kitchen", "bed", "bath", "laundry", "garage", "office", "dining", "hall", "yard", "plain"];
  const roomList = () => h("details", {}, h("summary", {}, "Rooms"), h("div", { class: "fields" }, data.place.rooms.map((one, i) => { const [, , w, d] = one.box; return h("div", { class: "roomrow" }, h("input", { value: one.name, maxlength: 80, "aria-label": `Name of ${one.name}`, onchange: (event) => { const called = event.target.value.trim(); if (called) change((place) => { place.rooms[i].name = called; }); } }), h("select", { "aria-label": `Use of ${one.name}`, onchange: (event) => change((place) => { place.rooms[i].use = event.target.value; }) }, USES.map((use) => h("option", { value: use, selected: use === (one.use || "plain") }, title(use)))), h("small", { class: "soft" }, `${floors().length ? `${floors().find((other) => other.level === (one.level || 0))?.name}. ` : ""}${one.outline ? "At most " : ""}${w.toFixed(2)} × ${d.toFixed(2)} m`)); })), h("div", { class: "row" }, h("button", { onclick: () => { walls = {}; chosen = null; hunt = null; placing = null; draw(); } }, "Move walls")));

  function drawSide() { const top = side.scrollTop; side.replaceChildren(...(walls ? moving() : placing ? putting() : hunt ? hunting() : chosen ? one(chosen) : overview()).flat(4).filter((kid) => kid !== false && kid != null)); side.scrollTop = top; }
  function draw() { drawTop(); drawStage(); drawSide(); }

  function walk({ to = null } = {}) {
    if (walking) return; if (to) visit(to); else if (chosen) visit(part(chosen).room);
    const shownRooms = new Map(data.drawing.rooms.map((one) => [one.id, one])), { unit } = data.drawing.real, ways = data.drawing.real.stairs || [];
    const { report } = data, name = h("strong", {}, ""), wait = h("p", { class: "wait" }, "Opening the place…"), pins = parts().filter((it) => it.kind !== "breaker" && shownRooms.has(it.room)).map((it) => ({ it, node: h("button", { class: "pin", hidden: true, style: { ...tone(it), ...(report.stopped[it.id] ? { background: "#7a2a24" } : {}) }, onclick: () => { leave(); hunt = null; chosen = it.id; draw(); } }, it.name) })); let plan = null;
    const aim = (it) => { const r = plan.rooms.find((other) => other.id === it.room), stood = plan.fitted.find((other) => other.room === it.room && other.kind === it.kind), lamp = it.kind === "light" && plan.lamps.find((other) => other.main && other.r.id === it.room); return lamp ? [lamp.x, lamp.y - .1, lamp.z] : stood ? [stood.x, Math.min(stood.high * .75, 1.5), stood.z] : (([x, z, w, d]) => [(x + (w * it.at[0]) / 100) * unit, it.kind === "light" && !r.out ? plan.HIGH - .15 : 1.1, (z + (d * it.at[1]) / 100) * unit])(shownRooms.get(it.room).box); };
    const tour = window.house.walk(engine(), data.drawing.rows, { from: to || part(chosen)?.room, toward: chosen && !to ? (made) => { plan = made; return aim(part(chosen)); } : undefined,
      onready: (error, made) => { if (error) wait.textContent = "This computer could not draw the place."; else { plan = made; wait.remove(); } },
      onroom: (r) => { name.textContent = r?.name || "Outside"; for (const node of box.querySelectorAll("[data-room]")) node.setAttribute("aria-pressed", String(node.dataset.room === r?.id)); climb.replaceChildren(...ways.filter((way) => way.room === r?.id).map((way) => h("button", { class: "main", onclick: () => { leave(); walk({ to: way.to }); } }, `${way.up ? "Up" : "Down"} to ${room(way.to).name}`))); },
      onmove: (seat, here) => { if (!plan) return; const taken = []; for (const pin of pins) pin.at = pin.it.room === here ? seat(aim(pin.it)) : null;
        for (const { node, at } of [...pins].sort((a, b) => (a.at?.[2] ?? 99) - (b.at?.[2] ?? 99))) { node.hidden = !at || at[0] < 3 || at[0] > 97 || at[1] < 10 || at[1] > 86; if (node.hidden) continue; const w = node.offsetWidth, x = Math.max(6, Math.min(innerWidth - w - 6, (at[0] * innerWidth) / 100 - w / 2)); let y = (at[1] * innerHeight) / 100; for (let n = 0; n < 12; n += 1) { const hit = taken.find((t) => x < t.x + t.w + 4 && x + w + 4 > t.x && Math.abs(y - t.y) < 28); if (!hit) break; y = hit.y - 29; } taken.push({ x, y, w }); node.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`; } } });
    const out = (event) => { if (event.key === "Escape") { leave(); draw(); } }, leave = () => { if (!walking) return; walking = null; tour.stop(); box.remove(); removeEventListener("keydown", out); };
    const climb = h("span", { class: "climb" }), box = h("div", { class: "walk", role: "dialog", "aria-modal": "true", "aria-label": "Walk around" }, tour.canvas, wait, pins.map((pin) => pin.node), h("div", { class: "over" }, name, climb, h("button", { onclick: () => { leave(); draw(); } }, "Back to the plan"), h("span", { class: "help" }, matchMedia("(pointer: coarse)").matches ? "Drag to look, tap the floor to walk" : "W A S D to walk, drag to look, or select the floor")),
      h("div", { class: "rooms" }, data.place.rooms.map((r) => h("button", { "data-room": r.id, "aria-pressed": "false", onclick: () => { if (!shownRooms.has(r.id)) { leave(); walk({ to: r.id }); return; } tour.go(r.id); tour.canvas.focus(); } }, r.name))));
    walking = tour; document.body.append(box); addEventListener("keydown", out); tour.canvas.focus();
  }

  addEventListener("house-lost", () => data && draw());
  addEventListener("beforeunload", (event) => { if (changed) event.preventDefault(); });
  let sized = innerWidth; addEventListener("resize", () => { if (Math.abs(innerWidth - sized) < 40 || !data || walking) return; sized = innerWidth; draw(); });
  const capture = window.franklinCapture({ h, ask, raw, say, guard, kinds, show: (made) => swap(async () => ({ ...made, unsaved: true })) });
  const recorder = window.franklinRecord({ h, ask, say, guard, walk, keeps: () => keeps, name: () => data.place.name, guest: () => guest, own, show: (made, saved) => swap(async () => ({ ...made, unsaved: !saved })) }, capture);
  (async () => {
    try { [data, examples] = await Promise.all([ask("/api/place"), ask("/api/examples")]); keeps = Boolean(data.keeps); guest = Boolean(data.guest);
      const mine = guest && keep.get("franklin-own"); if (mine) data = await ask("/api/view", JSON.parse(mine)).catch(() => data); } catch (error) {
      const last = keep.get("franklin-last"); if (!error.away || !last) { say(error.message); if (error.away) byId("stage").append(h("p", {}, "The computer that runs Franklin Environments cannot be reached. Check that it is on and that the app is running there.")); return; }
      data = JSON.parse(last); offline = true; byId("top").before(h("p", { class: "away", role: "status" }, "The computer cannot be reached. This is the place as last seen on this device, and changes will not work.", h("button", { onclick: () => location.reload() }, "Try again")));
    }
    onto(level); draw(); hear(); if (!home && !offline) recorder.open(); // A phone opens ready to record.
    window.environments = { get data() { return data; }, get tour() { return walking; }, pick, placeFrom, openFile, capture, recorder };
  })();
  if ("serviceWorker" in navigator && isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
