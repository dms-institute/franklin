// SPDX-License-Identifier: Apache-2.0
// The recorder: one button that films the rooms, then works them out and shows them. The numbers on the printed sheets tell which room is in view, so nothing has to be chosen.
window.franklinRecord = (kit, capture) => {
  "use strict";
  const { h, ask, say, guard } = kit, SET = 6, FLOOR = 181, wait = (ms) => new Promise((done) => setTimeout(done, ms));
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`, metres = (v) => v.toFixed(2);
  // idle: ready to record. live: the camera runs. film: a recorded video is read. work: the computer works it out. done: the answer is shown.
  let box = null, step = "idle", scan = null, answer = null, stream = null, awake = null, turn = 0, began = 0, words = "", kept = false, renamed = false;
  const sheet = () => (box ||= document.body.appendChild(h("div", { class: "tool rec", role: "dialog", "aria-modal": "true", "aria-label": "Record" })));
  const go = (to) => { step = to; draw(); };

  const open = guard(async () => {
    sheet(); step = "idle"; draw(); scan = await ask("/api/scan"); if (!box) return;
    if (scan.working) { follow(); return; }
    if (scan.auto && scan.answered) answer = await ask("/api/scan/answer"); draw();
  });
  function halt() { turn += 1; for (const track of stream?.getTracks() || []) { track.onended = null; track.stop(); } stream = null; awake?.release().catch(() => {}); awake = null; }
  function close() { halt(); box?.remove(); box = null; }

  const told = (text) => { words = text; const line = box?.querySelector("[data-told]"); if (line) line.textContent = text; };
  const start = guard(async () => {
    const mine = (turn += 1), got = await capture.camera(); if (!box || mine !== turn) { for (const track of got.getTracks()) track.stop(); return; }
    stream = got; answer = null; began = Date.now(); words = "Point across the room, so that sheets on two walls are in the picture."; go("live");
    navigator.wakeLock?.request("screen").then((lock) => { if (stream === got) awake = lock; else lock.release(); }, () => {});
    for (const track of got.getTracks()) track.onended = () => { say("The camera was stopped."); finish(); };
    const video = box.querySelector("video"), film = video.parentElement; video.srcObject = got; await video.play();
    // One picture is sent at a time, so a slow network only makes this slower.
    while (mine === turn && box) {
      const from = performance.now();
      if (video.videoWidth && !document.hidden) {
        film.style.aspectRatio = `${video.videoWidth}/${video.videoHeight}`;
        try {
          const made = await capture.send(await capture.jpeg(video, video.videoWidth, video.videoHeight), "live", true, "auto"); if (mine !== turn || !box) return;
          scan = made.state; film.querySelector("svg")?.remove(); video.after(capture.outline(made.sheets)); told(capture.coach());
        } catch (error) {
          if (mine !== turn) return;
          if (!error.away) { halt(); go("idle"); throw error; }
          told("The computer cannot be reached. Trying again…"); await wait(1500);
        }
      }
      const clock = box?.querySelector("[data-clock]"), s = Math.floor((Date.now() - began) / 1000); if (clock) clock.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      box?.querySelector("[data-seen]")?.replaceChildren(...progress()); await wait(Math.max(150, 600 - (performance.now() - from)));
    }
  });
  const film = guard(async (file) => {
    if (!file) return; answer = null; words = "Reading the video…"; go("film");
    try { await capture.film(file, "auto", told); } catch (error) { go("idle"); throw error; }
    scan = await ask("/api/scan"); await finish();
  });
  const finish = guard(async () => {
    halt(); if (!box) return;
    if (!scan?.photos.length) { go("idle"); say("No sheet was seen, so there is nothing to work out yet."); return; }
    answer = null; kept = false; go("work"); scan = await ask("/api/scan/solve", {}); await follow();
  });
  const follow = guard(async () => {
    const mine = (turn += 1); go("work");
    while (box && mine === turn) { try { scan = await ask("/api/scan"); if (!scan.working) break; } catch (error) { if (!error.away) { go("idle"); throw error; } } await wait(900); }
    if (!box || mine !== turn) return; answer = await ask("/api/scan/answer"); renamed = false; go("done");
    if (answer.view && kit.keeps()) { await ask("/api/place", answer.place); kept = true; draw(); } else if (answer.view && kit.guest()) { kit.own(answer.place); kept = true; draw(); }
  });
  const enter = (walk) => guard(async () => {
    let made = answer.view; if (renamed) { made = await ask("/api/view", answer.place); if (kit.keeps()) { kept = false; await ask("/api/place", answer.place); kept = true; } else if (kit.guest()) kit.own(answer.place); }
    close(); await kit.show(made, kept); if (walk) kit.walk();
  });
  const clear = guard(async () => { if (!confirm("Remove the pictures of this recording and start over?")) return; scan = await ask("/api/scan/clear", {}); capture.forget(); answer = null; draw(); });

  // One square for every sheet of a room's set. It fills in once the sheet was seen.
  const progress = () => (scan?.auto ? scan.rooms : []).map((room) => { const n = Number(room.id.slice(5)), set = [...Array(SET).keys()].map((i) => (n - 1) * SET + 1 + i), floor = FLOOR + n - 1;
    return h("div", { class: "set", "aria-label": `${room.name}: ${plural(room.sheets.length, "sheet")} seen` }, h("b", {}, room.name), [...set, floor].map((one) => h("i", { class: room.sheets.includes(one) ? "on" : "" }, one === floor ? "F" : String(one)))); });
  const live = () => Boolean(navigator.mediaDevices?.getUserMedia);
  const face = () => h("span", { class: "shutter" }, h("span", {}));
  function button() {
    if (live()) return h("button", { class: "record", onclick: start }, face(), scan?.auto && scan.photos.length ? "Record more" : "Record");
    // Without a secure address a page may not run the camera, but the phone's own camera app can film for it.
    return h("label", { class: "record" }, face(), scan?.auto && scan.photos.length ? "Record more" : "Record", h("input", { type: "file", accept: "video/*", capture: "environment", onchange: (event) => { const [file] = event.target.files; event.target.value = ""; film(file); } }));
  }
  const byHand = () => scan && !scan.auto && scan.photos.length > 0;
  const more = (tab) => () => { close(); capture.open(tab); };
  const pages = {
    idle: () => [h("div", { class: "mid" }, byHand() ? [h("p", {}, "A scan with rooms chosen by hand is still open."), h("div", { class: "row" }, h("button", { class: "main", onclick: more("pictures") }, "Go on with it"), h("button", { onclick: clear }, "Clear it and record"))]
      : [button(), h("p", {}, "Walk along the walls and point across each room. Take a slow look through every doorway."), kit.guest() && h("p", { class: "soft small" }, "Tape up the printed sheets first. Only you can see your recording. It is used to measure the rooms and deleted after two hours."), h("div", { class: "sets" }, progress()),
        scan?.auto && scan.photos.length > 0 && h("div", { class: "row" }, h("button", { onclick: answer ? () => go("done") : finish }, answer ? "Show the rooms" : "Work out the rooms"), h("button", { onclick: clear }, "Start over"))]),
      h("div", { class: "foot" }, h("button", { onclick: close }, `Open ${kit.name()}`), h("button", { onclick: more("sheets") }, "Print the sheets"))],
    live: () => [h("div", { class: "view" }, h("div", { class: "film" }, h("video", { playsinline: true, muted: true })), h("div", { class: "sets", "data-seen": "" }, progress()), h("span", { class: "clock" }, h("i", {}), h("span", { "data-clock": "" }, "0:00"))),
      h("div", { class: "foot" }, h("p", { "data-told": "", role: "status" }, words), h("button", { class: "record going", onclick: finish }, face(), "Stop"))],
    film: () => [h("div", { class: "mid" }, h("span", { class: "busy" }), h("h2", {}, "Reading the recording"), h("p", { "data-told": "", role: "status" }, words), h("p", { class: "soft" }, "Keep this open until it is done."))],
    work: () => [h("div", { class: "mid" }, h("span", { class: "busy" }), h("h2", {}, "Working out the rooms"), h("p", {}, `From ${plural(scan?.photos.length || 0, "picture")}. The computer goes on even if the phone sleeps.`), h("div", { class: "sets" }, progress()))],
    done: () => { const place = answer.place;
      return [h("div", { class: "body" }, answer.view ? [h("h2", {}, plural(place.rooms.length, "room"), " measured"),
        h("div", { class: "fields" }, h("label", {}, "Name of this place", h("input", { value: place.name, maxlength: 80, onchange: (event) => { place.name = event.target.value.trim() || place.name; renamed = true; } }))),
        place.rooms.map((room) => { const [w, d] = answer.inside[room.id], [a, b] = answer.doubt[room.id]; return h("div", { class: "found" }, h("span", { class: "swatch", style: { background: room.paint || "transparent" }, title: "Wall color" }), h("input", { value: room.name, maxlength: 80, "aria-label": `Name of ${room.name}`, onchange: (event) => { room.name = event.target.value.trim() || room.name; renamed = true; } }), h("strong", {}, `${metres(w)} × ${metres(d)} m`), h("small", {}, `give or take ${Math.max(1, Math.round(Math.max(a, b) * 100))} cm`)); }),
        h("p", { class: "soft" }, kept ? kit.guest() ? "Kept on this device only." : "Kept on the computer." : "Not saved yet. Open it, then select “Save place file”.", " Check one wall with a tape measure before you rely on these sizes.")]
        : [h("h2", {}, "Not enough to go on yet"), h("p", {}, "What you recorded is kept. Record what is missing and it is added.")],
        answer.notes.length > 0 && [h("h3", {}, answer.view ? "What would make it better" : "What is still needed"), h("ul", { class: "tips" }, answer.notes.map((one) => h("li", {}, one)))]),
      h("div", { class: "foot" }, answer.view ? h("div", { class: "row" }, h("button", { class: "main", onclick: enter(true) }, "Walk around"), h("button", { onclick: enter(false) }, "Open the plan"), h("button", { onclick: () => go("idle") }, "Record more")) : button(), h("button", { class: "plain", onclick: more("mark") }, "Mark doors, windows and parts"))]; },
  };
  function draw() { if (!box) return; box.dataset.step = step; box.replaceChildren(...pages[step]().flat(4).filter((kid) => kid !== false && kid != null)); }
  addEventListener("visibilitychange", () => { if (!document.hidden && stream && !awake) navigator.wakeLock?.request("screen").then((lock) => { if (stream) awake = lock; else lock.release(); }, () => {}); });
  return { open, close, get state() { return { step, scan, answer, words }; } };
};
