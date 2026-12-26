// SPDX-License-Identifier: Apache-2.0
// Measuring rooms from pictures of printed sheets, and letting a phone in. Pictures go to the computer that runs Franklin Environments and nowhere else.
window.franklinCapture = (kit) => {
  "use strict";
  const { h, ask, say, guard } = kit, KINDS = [["door", "Door"], ["gap", "Open doorway"], ["window", "Window"], ["garage", "Garage door"], ["ceiling", "Ceiling edge"]];
  const LONG = 1920, wait = (ms) => new Promise((done) => setTimeout(done, ms)), svgNS = "http://www.w3.org/2000/svg";
  let scan = null, box = null, tab = "sheets", here = null, stream = null, live = 0, looked = null, sending = 0, kind = "door", taps = [], shown = null, answer = null, poll = 0;
  const urls = new Map();
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`, name = (kindOf) => KINDS.find(([id]) => id === kindOf)?.[1] || kindOf;
  const svg = (inner, view, attrs = {}) => { const node = document.createElementNS(svgNS, "svg"); node.setAttribute("viewBox", view); for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value); for (const [tag, values] of inner) { const kid = document.createElementNS(svgNS, tag); for (const [key, value] of Object.entries(values)) if (key === "text") kid.textContent = value; else kid.setAttribute(key, value); node.append(kid); } return node; };

  // Pictures need the code as a header, which an <img> cannot send.
  async function picture(id) { if (!urls.has(id)) urls.set(id, kit.raw(`/api/scan/photo/${id}`).then((got) => got.blob()).then(URL.createObjectURL)); return urls.get(id).catch((error) => { urls.delete(id); throw error; }); }
  const image = (id, attrs) => { const node = h("img", { alt: "", ...attrs }); picture(id).then((url) => { node.src = url; }, () => {}); return node; };

  function open(at) {
    if (!box) { box = h("div", { class: "tool", role: "dialog", "aria-modal": "true", "aria-label": "Measure rooms" }); document.body.append(box); addEventListener("keydown", key); }
    if (at) tab = at; draw();
    guard(async () => { scan = await ask("/api/scan"); here = here && scan.rooms.some((one) => one.id === here) ? here : scan.rooms[0]?.id; if (scan.photos.length && !at) tab = "pictures"; if (scan.answered || scan.working) follow(); draw(); })();
  }
  const key = (event) => { if (event.key === "Escape") { if (shown) { shown = null; taps = []; draw(); } else close(); } };
  function close() { stop(); box?.remove(); box = null; removeEventListener("keydown", key); }
  const update = async (values) => { scan = await ask("/api/scan", { rooms: scan.rooms.map(({ id, name: called, use }) => ({ id, name: called, use })), ...values }); answer = null; draw(); };

  // Step 1
  async function print(first, rooms) { // Each room has its own numbers, so that the sheets tell which room a picture shows.
    const [walls, floors] = await Promise.all([ask(`/api/scan/sheets?first=${first * 6 - 5}&count=${rooms * 6}`), ask(`/api/scan/sheets?first=${180 + first}&count=${rooms}`)]);
    const set = (one) => (one.floor ? one.id - 180 : Math.ceil(one.id / 6)), pages = [...walls, ...floors].sort((a, b) => set(a) - set(b)).map((one) => { const code = h("div", { class: "code" }); code.innerHTML = one.svg; return h("section", {}, h("p", {}, one.floor ? "Lay flat on the floor" : "This edge up ↑"), code, h("p", {}, h("b", {}, `Room ${set(one)} · Sheet ${one.id}`), one.floor ? " for the floor" : " for a wall"), h("small", {}, "The black square should be 150 mm wide. Measure it, and enter what you measured in the app.")); });
    const paper = h("div", { class: "paper", style: { "--cell": "18.75mm" } }, pages); document.body.append(paper); const done = () => { paper.remove(); removeEventListener("afterprint", done); }; addEventListener("afterprint", done); window.print();
  }
  function sheets() {
    const rooms = h("input", { type: "number", min: 1, max: 10, value: Math.max(1, Math.min(10, scan.rooms.length || 1)) }), first = h("input", { type: "number", min: 1, max: 20, value: 1 }), square = h("input", { type: "number", min: 40, max: 1000, step: .5, value: scan.square_mm, onchange: guard(() => update({ square_mm: Number(square.value) })) });
    return [h("h2", {}, "Print and hang the sheets"), h("p", {}, "Plain walls give a camera nothing to hold on to. Each printed sheet has its own pattern of a known size, so pictures of them give true measurements."),
      h("ol", {}, h("li", {}, "Print on A4 or Letter at 100%, not “fit to page”."), h("li", {}, "Each room gets its own set, marked with the room: six for the walls and one for the floor. Do not mix sets, because the sheets tell the app which room it sees."), h("li", {}, "Tape at least one sheet to each of the four walls, flat, with the arrow up. Put the other two on the long walls."), h("li", {}, "Lay one floor sheet flat on the floor of at least one room. One in each room is better.")),
      h("div", { class: "row fields" }, h("label", {}, "Rooms to measure", rooms), h("label", {}, "First room number", first), h("button", { class: "main", onclick: guard(() => print(Math.min(20, Math.max(1, Math.round(first.value))), Math.min(10, 21 - first.value, Math.max(1, Math.round(rooms.value))))) }, "Print sheets")),
      h("div", { class: "row fields" }, h("label", {}, "Black square, as measured on paper (mm)", square)), h("p", { class: "soft" }, "Measure one printed square with a ruler. Every size in the result depends on this number."),
      h("div", { class: "row" }, h("button", { onclick: () => go("pictures") }, "The sheets are up"))];
  }

  // Step 2
  const uses = [["living", "Living room"], ["kitchen", "Kitchen"], ["bed", "Bedroom"], ["bath", "Bathroom"], ["hall", "Hall"], ["dining", "Dining room"], ["office", "Office"], ["laundry", "Laundry"], ["garage", "Garage"], ["plain", "Other"]];
  function rooms() {
    const pick = h("select", { "aria-label": "Add a room", onchange: guard(async () => {
      const [use, words] = uses.find(([id]) => id === pick.value), same = scan.rooms.filter((one) => one.name.startsWith(words)).length; let n = scan.rooms.length + 1; while (scan.rooms.some((one) => one.id === `room-${n}`)) n += 1;
      const called = use === "plain" ? prompt("Name of the room") : same ? `${words} ${same + 1}` : words; if (!called) { draw(); return; }
      here = `room-${n}`; await update({ rooms: [...scan.rooms.map(({ id, name: old, use: u }) => ({ id, name: old, use: u })), { id: here, name: called, use }] });
    }) }, h("option", { value: "" }, scan.rooms.length ? "Add a room" : "Which room are you in?"), uses.map(([id, words]) => h("option", { value: id }, words)));
    return h("div", { class: "row" }, scan.rooms.map((one) => h("button", { "aria-pressed": String(one.id === here), onclick: () => { here = one.id; draw(); } }, one.name, h("small", {}, ` ${one.photos}`))), pick);
  }
  function coach() {
    if (looked == null) return "Stand so that sheets on two walls are in the picture.";
    if (!looked.sheets.length) return "No sheet in view. Move closer, or turn towards one.";
    if (looked.twice.length) return `Sheet ${looked.twice[0]} is there twice. Every sheet may hang once.`;
    if (looked.sheets.length === 1) return "One sheet in view. Step back or turn until there are two or more.";
    return looked.kept ? "Good. Take a step sideways." : "Already have this view. Take a step sideways.";
  }
  const outline = (sheets) => svg(sheets.flatMap(({ id, corners }) => { const at = corners.map(([x, y]) => [x * 1000, y * 1000]), mid = at.reduce((sum, p) => [sum[0] + p[0] / 4, sum[1] + p[1] / 4], [0, 0]); return [["polygon", { points: at.map((p) => p.join(",")).join(" ") }], ["circle", { cx: mid[0], cy: mid[1], r: 0, "data-id": id }]]; }), "0 0 1000 1000", { preserveAspectRatio: "none" });
  async function jpeg(source, w, h_) { const k = Math.min(1, LONG / Math.max(w, h_)), canvas = document.createElement("canvas"); canvas.width = Math.round(w * k); canvas.height = Math.round(h_ * k); const pen = canvas.getContext("2d"); pen.imageSmoothingQuality = "high"; pen.drawImage(source, 0, 0, canvas.width, canvas.height); return new Promise((done) => canvas.toBlob(done, "image/jpeg", .9)); }
  async function send(blob, lens, moving, room = here) {
    const answered = await kit.raw(`/api/scan/photo?room=${encodeURIComponent(room)}&lens=${lens}&live=${moving ? 1 : 0}`, { method: "POST", headers: { "Content-Type": "image/jpeg" }, body: blob }), made = await answered.json();
    scan = made.state; looked = made; if (made.kept) answer = null; return made;
  }
  const files = guard(async (list) => {
    const all = [...list]; let used = 0, empty = 0;
    for (const file of all) {
      sending += 1; note(`Reading ${sending > 1 ? "pictures" : file.name}…`);
      try {
        if (file.type.startsWith("video/")) used += await film(file);
        else { const drawn = await createImageBitmap(file, { imageOrientation: "from-image" }), made = await send(await jpeg(drawn, drawn.width, drawn.height), "photo", false); drawn.close(); used += 1; if (!made.sheets.length) empty += 1; }
      } finally { sending -= 1; }
    }
    draw(); say(`${plural(used, "picture")} added${empty ? `, ${empty} without a sheet in ${empty === 1 ? "it" : "them"}` : ""}.`);
  });
  async function film(file, room = here, told = note) {
    const video = h("video", { muted: true, playsinline: true, preload: "auto" }), url = URL.createObjectURL(file); video.muted = true; let kept = 0;
    try {
      await new Promise((done, fail) => { video.onloadeddata = done; video.onerror = () => fail(new Error("This browser cannot read this video. Take pictures instead.")); video.src = url; });
      const step = Math.max(.4, video.duration / 300);
      for (let at = 0; at < video.duration; at += step) { await new Promise((done) => { video.onseeked = done; video.currentTime = at; }); const made = await send(await jpeg(video, video.videoWidth, video.videoHeight), "video", true, room); kept += made.kept ? 1 : 0; told(`Reading the video: ${Math.round((at / video.duration) * 100)}%, ${plural(kept, "picture")} kept`); }
    } finally { URL.revokeObjectURL(url); }
    return kept;
  }
  const note = (text) => { const line = box?.querySelector("[data-coach]"); if (line) line.textContent = text; };
  async function camera() { try { return await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1440 } } }); } catch { throw new Error("The camera did not start. Allow it for this page, or take pictures instead."); } }
  const start = guard(async () => {
    stream = await camera();
    if (!box) { stop(); return; }
    looked = null; draw(); const mine = (live += 1), video = box.querySelector("video"); video.srcObject = stream; await video.play();
    // One picture is sent at a time, so a slow network only makes this slower.
    while (mine === live && stream && box) {
      const began = performance.now();
      if (video.videoWidth && !document.hidden) { try { await send(await jpeg(video, video.videoWidth, video.videoHeight), "live", true); } catch (error) { stop(); draw(); throw error; } if (mine !== live || !box) return; video.parentElement.style.aspectRatio = `${video.videoWidth}/${video.videoHeight}`; video.parentElement.querySelector("svg")?.remove(); video.after(outline(looked.sheets)); note(coach()); box.querySelector("[data-seen]").replaceChildren(...seen()); }
      await wait(Math.max(150, 650 - (performance.now() - began)));
    }
  });
  function stop() { live += 1; for (const track of stream?.getTracks() || []) track.stop(); stream = null; }
  const seen = () => { const room = scan.rooms.find((one) => one.id === here); return room ? [h("b", {}, plural(room.photos, "picture")), room.sheets.length ? ` Sheets seen: ${room.sheets.join(", ")}` : " No sheet seen yet"] : []; };
  function pictures() {
    if (!here) return [h("h2", {}, "Take pictures"), h("p", {}, "Start with the room you are in."), rooms()];
    const pick = (attrs, words, look = "") => h("label", { class: `file ${look}` }, words, h("input", { type: "file", ...attrs, onchange: (event) => { files(event.target.files); event.target.value = ""; } })), camera = Boolean(navigator.mediaDevices?.getUserMedia), room = scan.photos.filter((one) => one.room === here);
    return [h("h2", {}, "Take pictures"), rooms(),
      stream ? h("div", { class: "film" }, h("video", { playsinline: true, muted: true })) : !room.length && h("ul", { class: "tips" }, h("li", {}, "Walk along the walls and point across the room. Aim for 15 to 20 pictures in each room."), h("li", {}, "Keep sheets of two walls in as many pictures as you can. Do not zoom."), h("li", {}, "Take a few through each doorway, with sheets of both rooms in the picture. That joins the rooms.")),
      h("p", { "data-coach": "", role: "status" }, coach()), h("p", { class: "soft", "data-seen": "" }, seen()),
      h("div", { class: "row" }, camera && h("button", { class: stream ? "" : "main", onclick: () => { if (stream) { stop(); draw(); } else start(); } }, stream ? "Stop the camera" : "Start the camera"), pick({ accept: "image/*", capture: "environment" }, "Take a picture", camera ? "" : "main"), pick({ accept: "image/*,video/*", multiple: true }, "Choose pictures or a video")),
      !camera && h("p", { class: "soft" }, "The live camera needs a secure (https) address. Single pictures work without it."),
      h("div", { class: "thumbs" }, room.slice(-60).reverse().map((one) => h("button", { onclick: () => { stop(); shown = one.id; tab = "mark"; draw(); }, "aria-label": `Picture ${one.id}, ${plural(one.sheets.length, "sheet")}` }, image(one.id), h("small", { class: one.sheets.length ? "" : "bad-text" }, plural(one.sheets.length, "sheet")))))];
  }

  // Step 3
  const mark = guard(async (marks) => { scan = await ask("/api/scan/marks", { marks }); answer = null; draw(); });
  function marks() {
    const photo = scan.photos.find((one) => one.id === shown);
    if (!photo) return [h("h2", {}, "Mark doors, windows and parts"), h("p", {}, "Pick a picture that shows one clearly. This step can be skipped."), scan.rooms.map((room) => [h("h3", {}, room.name), h("div", { class: "thumbs" }, scan.photos.filter((one) => one.room === room.id && one.sheets.length).map((one) => { const n = scan.marks.filter((m) => m.photo === one.id).length; return h("button", { onclick: () => { shown = one.id; draw(); }, "aria-label": `Picture ${one.id}` }, image(one.id), n > 0 && h("small", {}, plural(n, "mark"))); }))])];
    const own = scan.marks.map((one, i) => ({ one, i })).filter(({ one }) => one.photo === photo.id), two = KINDS.some(([id]) => id === kind) && kind !== "ceiling";
    const shapes = [...own.map(({ one }) => one), ...(taps.length ? [{ points: taps, kind }] : [])].flatMap(({ points }) => (points.length === 2 ? [["rect", { x: Math.min(points[0][0], points[1][0]) * 1000, y: Math.min(points[0][1], points[1][1]) * 1000, width: Math.abs(points[0][0] - points[1][0]) * 1000, height: Math.abs(points[0][1] - points[1][1]) * 1000 }]] : [["path", { d: `M${points[0][0] * 1000 - 18} ${points[0][1] * 1000}h36M${points[0][0] * 1000} ${points[0][1] * 1000 - 24}v48` }]]));
    const frame = h("div", { class: "film tap", style: { "aspect-ratio": `${photo.size[0]}/${photo.size[1]}` }, onclick: (event) => { const at = frame.getBoundingClientRect(), point = [(event.clientX - at.left) / at.width, (event.clientY - at.top) / at.height].map((v) => Math.min(1, Math.max(0, v))); taps.push(point); if (taps.length < (two ? 2 : 1)) { draw(); return; } const points = taps, part = !KINDS.some(([id]) => id === kind); taps = []; mark([...scan.marks, { photo: photo.id, kind: part ? "part" : kind, points, ...(part ? { part: kind } : {}) }]); } }, image(photo.id), svg(shapes, "0 0 1000 1000", { preserveAspectRatio: "none" }));
    return [h("div", { class: "row" }, h("button", { onclick: () => { shown = null; taps = []; draw(); } }, "All pictures"), h("select", { "aria-label": "What to mark", onchange: (event) => { kind = event.target.value; taps = []; draw(); } }, h("optgroup", { label: "The room" }, KINDS.map(([id, words]) => h("option", { value: id, selected: id === kind }, words))), h("optgroup", { label: "Working parts" }, kit.kinds().map((id) => h("option", { value: id, selected: id === kind }, id)))), h("span", {}, two ? (taps.length ? "Now the opposite corner" : `Tap one corner of the ${name(kind).toLowerCase()}, then the opposite one`) : kind === "ceiling" ? "Tap where a wall meets the ceiling" : `Tap the ${kind}`)),
      frame, h("ul", {}, own.map(({ one, i }) => h("li", {}, h("button", { onclick: () => mark(scan.marks.filter((_, n) => n !== i)) }, h("span", {}, name(one.part || one.kind)), h("small", {}, "remove"))))),
      h("div", { class: "row" }, h("button", { onclick: guard(async () => { scan = await ask("/api/scan/remove", { photo: photo.id }); shown = null; answer = null; draw(); }) }, "Remove this picture"))];
  }

  // Step 4
  const follow = guard(async () => { const mine = (poll += 1); while (box && mine === poll) { scan = await ask("/api/scan"); if (!scan.working) break; if (tab === "result") draw(); await wait(1500); } if (box && mine === poll && scan.answered) { answer = await ask("/api/scan/answer"); if (tab === "result") draw(); } });
  const solve = guard(async () => { answer = null; scan = await ask("/api/scan/solve", {}); draw(); follow(); });
  const metres = (v) => `${v.toFixed(2)} m`;
  function result() {
    const height = h("input", { type: "number", min: 1.8, max: 6, step: .01, value: scan.ceiling_m ?? "", placeholder: "not measured", onchange: guard(() => update({ ceiling_m: height.value ? Number(height.value) : null })) }), title = h("input", { value: scan.name, maxlength: 80, onchange: guard(() => update({ name: title.value })) });
    return [h("h2", {}, "The measured place"), h("div", { class: "row fields" }, h("label", {}, "Name", title), h("label", {}, "Ceiling height (m)", height)),
      h("div", { class: "row" }, h("button", { class: answer?.view ? "" : "main", disabled: scan.working || !scan.photos.length, onclick: solve }, scan.working ? `Working it out from ${plural(scan.photos.length, "picture")}…` : answer ? "Work it out again" : "Work out the rooms"), answer?.view && h("button", { class: "main", onclick: () => { close(); kit.show(answer.view); } }, "Open this place in 3D")),
      !scan.photos.length && h("p", {}, "Take some pictures first."),
      answer?.view && [h("table", {}, h("tr", {}, ["Room", "Inside size", "Give or take"].map((one) => h("th", {}, one))), answer.view.place.rooms.map((room) => { const [w, d] = answer.inside[room.id], [a, b] = answer.doubt[room.id]; return h("tr", {}, h("td", {}, room.paint && h("span", { class: "dot", style: { "--of": room.paint } }), room.name), h("td", {}, `${metres(w)} × ${metres(d)}`), h("td", {}, `${(a * 100).toFixed(0)} × ${(b * 100).toFixed(0)} cm`)); })), h("p", { class: "soft" }, "Check one wall with a tape measure before you rely on these sizes. The colored square is the wall color seen around the sheets.")],
      answer?.notes.length > 0 && [h("h3", {}, answer.view ? "What would make it better" : "What is still needed"), h("ul", { class: "tips" }, answer.notes.map((one) => h("li", {}, one)))],
      h("p", { class: "soft" }, "Pictures stay in the memory of the computer that runs this, until it stops or you clear them. Save the place file to keep the result."), h("div", { class: "row" }, h("button", { onclick: guard(async () => { if (!confirm("Remove all pictures and rooms of this scan?")) return; stop(); scan = await ask("/api/scan/clear", {}); urls.clear(); answer = null; here = null; shown = null; go("sheets"); }) }, "Clear this scan"))];
  }
  function go(to) { if (to !== "pictures") stop(); tab = to; shown = null; taps = []; draw(); box.querySelector(".body").scrollTop = 0; }
  function draw() {
    if (!box) return; const top = box.querySelector(".body")?.scrollTop || 0, video = stream && tab === "pictures" ? box.querySelector("video") : null;
    const page = scan ? { sheets, pictures, mark: marks, result }[tab]() : [h("p", {}, "Opening…")];
    box.replaceChildren(h("div", { class: "head" }, h("b", {}, "Measure rooms"), h("nav", {}, [["sheets", "Sheets"], ["pictures", "Pictures"], ["mark", "Mark"], ["result", "Result"]].map(([id, words]) => h("button", { "aria-pressed": String(tab === id), onclick: () => go(id) }, words))), h("button", { onclick: close }, "Close")), h("div", { class: "body" }, page));
    // The running camera picture moves into the new page.
    if (video?.srcObject) { box.querySelector("video").replaceWith(video); video.play().catch(() => {}); }
    box.querySelector(".body").scrollTop = top;
  }

  // Letting a phone in. Only the computer itself may see or change this.
  const phone = guard(async () => {
    let state = await ask("/api/phone"); const sheet = h("div", { class: "tool" }), away = () => sheet.remove(); document.body.append(sheet);
    const set = (values) => guard(async () => { state = await ask("/api/phone", values()); paint(); })();
    function paint() {
      const address = h("input", { placeholder: "https://my-computer.example.ts.net", size: 34 });
      sheet.replaceChildren(h("div", { class: "head" }, h("b", {}, "Use a phone"), h("nav", {}), h("button", { onclick: away }, "Close")), h("div", { class: "body" }, h("h2", {}, "Take the pictures with your phone"), h("p", {}, "The phone only shows the app and takes pictures. This computer does the work and keeps everything."),
        h("div", { class: "row" }, h("button", { class: state.on ? "" : "main", onclick: () => set(() => ({ on: !state.on })) }, state.on ? "Stop letting phones in" : "Let phones on this network in")),
        state.addresses.map((one) => { const [size, path] = (one.square || "").split(/ (.*)/s); return h("div", { class: "pair" }, path && svg([["path", { d: `M0 0h${size}v${size}H0z`, fill: "#fff" }], ["path", { d: path }]], `0 0 ${size} ${size}`, { "shape-rendering": "crispEdges", role: "img", "aria-label": "Code to scan with the phone" }), h("div", {}, h("p", {}, "Scan this with the phone's camera, or open"), h("p", {}, h("code", {}, one.address)), h("p", {}, "and enter ", h("code", {}, state.code)), h("p", { class: "soft" }, one.secure ? "Secure address: the live camera works, and the app can be installed from the browser's menu." : /^http:\/\/100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(one.address) ? "Your private network, such as Tailscale. Single pictures work. Installing the app and the live camera need a secure address." : "Same Wi-Fi only, and not encrypted, so use it on a network you trust. Single pictures work. Installing the app and the live camera need a secure address."))); }),
        h("h3", {}, "Secure address"), h("p", { class: "soft" }, "A service such as Tailscale can give this computer an https address that only your own devices reach. Point it at ", h("code", {}, location.origin), ", then enter it here."), h("div", { class: "row fields" }, address, h("button", { onclick: () => set(() => ({ address: address.value })) }, "Use this address"))));
    }
    paint();
  });
  return { open, close, phone, camera, film, send, jpeg, outline, coach, svg, forget: () => { urls.clear(); answer = null; }, get state() { return { scan, answer, tab }; } };
};
