// WebGL mesh viewer adapted from the PhysIDE Wren package viewer.
function viewer(canvas) {
  let centre, span, count, dist, fitScale;
  let yaw, pitch, explode;
  let dragging = false,
    lastX = 0,
    lastY = 0;
  const gl = canvas.getContext("webgl", { antialias: true, depth: true });
  if (!gl) {
    return;
  }
  function hexRgb(hex) {
    const h = (hex || "#8da0b3").replace("#", "");
    return [0, 2, 4].map((i) => parseInt(h.substr(i, 2) || "80", 16) / 255);
  }
  const VS = `attribute vec3 aPos,aNormal,aColor,aCentroid; uniform mat4 uProj,uView; uniform float uExplode; uniform vec3 uCentre; varying vec3 vN,vC; void main(){ vec3 p=aPos+(aCentroid-uCentre)*uExplode; vN=aNormal; vC=aColor; gl_Position=uProj*uView*vec4(p,1.0); }`;
  const FS = `precision mediump float; varying vec3 vN,vC; void main(){ vec3 N=normalize(vN); vec3 L=normalize(vec3(0.4,-0.5,0.8)); float d=max(dot(N,L),0.0); gl_FragColor=vec4(vC*(0.63+0.42*d),1.0); }`;
  function compile(t, s) {
    const sh = gl.createShader(t);
    gl.shaderSource(sh, s);
    gl.compileShader(sh);
    return sh;
  }
  const prog = gl.createProgram();
  gl.attachShader(prog, compile(gl.VERTEX_SHADER, VS));
  gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, FS));
  gl.linkProgram(prog);
  gl.useProgram(prog);
  const buffers = new Map();
  function bind(name, arr) {
    if (!buffers.has(name)) buffers.set(name, gl.createBuffer());
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers.get(name));
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, name);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 0, 0);
  }
  function upload(scene) {
    const bounds = scene.bounds_mm;
    centre = [0, 1, 2].map((i) => (bounds.minimum[i] + bounds.maximum[i]) / 2);
    span = Math.max(
      ...[0, 1, 2].map((i) => bounds.maximum[i] - bounds.minimum[i]),
      1e-3,
    );
    fitScale =
      (bounds.maximum[2] - bounds.minimum[2]) / span > 0.38 ? 1.95 : 1.58;
    const positions = [],
      normals = [],
      colors = [],
      centroids = [];
    for (const obj of scene.objects) {
      const rgb = hexRgb(obj.color_hex);
      let cx = 0,
        cy = 0,
        cz = 0;
      for (const v of obj.vertices) {
        cx += v[0];
        cy += v[1];
        cz += v[2];
      }
      const n = obj.vertices.length || 1;
      const oc = [cx / n, cy / n, cz / n];
      const smooth = obj.normals && obj.normals.length === obj.vertices.length;
      for (const tri of obj.triangles) {
        const a = obj.vertices[tri[0]],
          b = obj.vertices[tri[1]],
          c = obj.vertices[tri[2]];
        const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]],
          w = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        let nx = u[1] * w[2] - u[2] * w[1],
          ny = u[2] * w[0] - u[0] * w[2],
          nz = u[0] * w[1] - u[1] * w[0];
        const l = Math.hypot(nx, ny, nz) || 1;
        nx /= l;
        ny /= l;
        nz /= l;
        for (let k = 0; k < 3; k++) {
          const v = [a, b, c][k],
            nm = smooth ? obj.normals[tri[k]] : [nx, ny, nz];
          positions.push(v[0], v[1], v[2]);
          normals.push(nm[0], nm[1], nm[2]);
          colors.push(rgb[0], rgb[1], rgb[2]);
          centroids.push(oc[0], oc[1], oc[2]);
        }
      }
    }
    count = positions.length / 3;
    bind("aPos", positions);
    bind("aNormal", normals);
    bind("aColor", colors);
    bind("aCentroid", centroids);
  }
  gl.enable(gl.DEPTH_TEST);
  const uProj = gl.getUniformLocation(prog, "uProj");
  const uView = gl.getUniformLocation(prog, "uView");
  const uExplode = gl.getUniformLocation(prog, "uExplode");
  const uCentre = gl.getUniformLocation(prog, "uCentre");
  function persp(fovy, asp, n, f) {
    const k = 1 / Math.tan(fovy / 2);
    return [
      k / asp,
      0,
      0,
      0,
      0,
      k,
      0,
      0,
      0,
      0,
      (f + n) / (n - f),
      -1,
      0,
      0,
      (2 * f * n) / (n - f),
      0,
    ];
  }
  function lookAt(e, t, up) {
    const z = [e[0] - t[0], e[1] - t[1], e[2] - t[2]];
    let l = Math.hypot(...z) || 1;
    z.forEach((_, i) => (z[i] /= l));
    const x = [
      up[1] * z[2] - up[2] * z[1],
      up[2] * z[0] - up[0] * z[2],
      up[0] * z[1] - up[1] * z[0],
    ];
    l = Math.hypot(...x) || 1;
    x.forEach((_, i) => (x[i] /= l));
    const y = [
      z[1] * x[2] - z[2] * x[1],
      z[2] * x[0] - z[0] * x[2],
      z[0] * x[1] - z[1] * x[0],
    ];
    return [
      x[0],
      y[0],
      z[0],
      0,
      x[1],
      y[1],
      z[1],
      0,
      x[2],
      y[2],
      z[2],
      0,
      -(x[0] * e[0] + x[1] * e[1] + x[2] * e[2]),
      -(y[0] * e[0] + y[1] * e[1] + y[2] * e[2]),
      -(z[0] * e[0] + z[1] * e[1] + z[2] * e[2]),
      1,
    ];
  }
  function draw() {
    if (!count) return;
    const w = Math.max(
      1,
      Math.floor(canvas.clientWidth * Math.min(devicePixelRatio, 2)),
    );
    const h = Math.max(
      1,
      Math.floor(canvas.clientHeight * Math.min(devicePixelRatio, 2)),
    );
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const eye = [
      centre[0] + dist * Math.cos(pitch) * Math.cos(yaw),
      centre[1] + dist * Math.cos(pitch) * Math.sin(yaw),
      centre[2] + dist * Math.sin(pitch),
    ];
    gl.uniformMatrix4fv(
      uProj,
      false,
      persp(0.85, Math.max(0.2, w / h), span * 0.01, span * 40),
    );
    gl.uniformMatrix4fv(uView, false, lookAt(eye, centre, [0, 0, 1]));
    gl.uniform1f(uExplode, explode);
    gl.uniform3fv(uCentre, centre);
    gl.drawArrays(gl.TRIANGLES, 0, count);
  }
  canvas.addEventListener("pointerdown", (e) => {
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    yaw += (e.clientX - lastX) * 0.01;
    pitch = Math.max(-1.5, Math.min(1.5, pitch + (e.clientY - lastY) * 0.01));
    lastX = e.clientX;
    lastY = e.clientY;
    draw();
  });
  canvas.addEventListener("pointerup", () => {
    dragging = false;
  });
  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      dist = Math.max(
        span * 0.3,
        Math.min(span * 8, dist + e.deltaY * span * 0.002),
      );
      draw();
    },
    { passive: false },
  );
  function fit() {
    yaw = -0.78;
    pitch = 0.43;
    dist =
      span *
      Math.max(
        fitScale,
        (1.65 * canvas.clientHeight) / Math.max(canvas.clientWidth, 1),
      );
    explode = 0;
    draw();
  }

  const zoom = (factor) => {
    dist = Math.min(span * 6, Math.max(span * 0.35, dist * factor));
    draw();
  };
  canvas.addEventListener("lostpointercapture", () => (dragging = false));
  canvas.onkeydown = (e) => {
    if (e.key === "ArrowLeft") yaw -= 0.12;
    else if (e.key === "ArrowRight") yaw += 0.12;
    else if (e.key === "ArrowUp") pitch = Math.min(1.5, pitch + 0.12);
    else if (e.key === "ArrowDown") pitch = Math.max(-1.5, pitch - 0.12);
    else if (e.key === "+") zoom(0.85);
    else if (e.key === "-") zoom(1.18);
    else return;
    e.preventDefault();
    draw();
  };
  new ResizeObserver(draw).observe(canvas);
  return {
    load(scene) {
      upload(scene);
      fit();
    },
    zoom,
    fit,
    split(on) {
      fit();
      if (on) {
        explode = 0.56;
        dist *= 1.48;
        draw();
      }
    },
  };
}
const el = (id) => document.getElementById(id);
const designs = [
  [
    "pinion-mini",
    "Pinion Mini",
    "Flight",
    "A compact three-blade rotor study with a low canopy and exposed arms. Compare the packaging with Wren’s enclosed camera body.",
    "XS",
    "Concept",
    "Original layout study. The P1 donor-frame build uses different geometry.",
  ],
  [
    "wren",
    "Wren 4",
    "Flight",
    el("intro").textContent,
    "v0.4",
    "Mechanical fit",
    "Unpowered prototype. Fit and flight unverified. Blades are illustrative.",
  ],
  [
    "actuator-bench",
    "Drive bench",
    "Actuation",
    "A shared fixture aligns the motor and test load. Inspect the shaft line and the sliding supports before testing a drive.",
    "P1",
    "Test fixture",
    "Guard panels hidden to show the fixture. Concept only.",
  ],
  [
    "shared-arm",
    "Reach 06",
    "Manipulation",
    "A removable six-axis arm with a pinned load fixture. The same joint layout carries forward to the mobile platforms.",
    "6 axes",
    "10 kg target",
    "Load capacity unverified. The fixture requires manual attachment.",
  ],
  [
    "wheeled-dog",
    "Wheeled dog",
    "Mobility",
    "Four articulated wheel modules carry a common deck. The removable power sled and front optics leave room for an arm.",
    "4 wheels",
    "Mobile base",
    "Concept study. Terrain and stability tests pending.",
  ],
  [
    "dog-with-arm",
    "Mobile arm",
    "Integration",
    "The shared arm mounts directly to the wheeled platform. The next test is whether the base stays stable as reach changes.",
    "1 arm",
    "Mobile base",
    "Concept study. Loaded travel remains untested.",
  ],
  [
    "centaur",
    "Centaur",
    "Coordination",
    "A two-arm torso on the four-wheel base separates upper-body experiments from the challenge of bipedal balance.",
    "2 arms",
    "Wheeled base",
    "Concept fairings. Clearance and coordinated motion unverified.",
  ],
  [
    "humanoid",
    "Humanoid",
    "Balance",
    "The Centaur upper body transfers to a two-legged frame. The first question is how the robot supports itself while shifting weight.",
    "2 legs",
    "Biped study",
    "Concept fairings. Balance, walking and payload unverified.",
  ],
];
const root = "/static/drones/collection/";
const canvas = el("orbit"),
  poster = el("poster"),
  hint = el("guidance");
let active, model, loaded, controller;
const cards = designs.map(([id, name], i) => {
  const a = document.createElement("a");
  a.href = "#" + id;
  const image = new Image();
  image.alt = "";
  image.src = root + id + ".webp";
  const label = document.createElement("span");
  label.textContent = name;
  a.append(image, label);
  el("studies").append(a);
  return a;
});
function pressed(mode) {
  for (const key of ["still", "inspect", "separate"])
    el(key).setAttribute("aria-pressed", String(mode === key));
}
function still() {
  controller?.abort();
  canvas.hidden = el("camera").hidden = true;
  poster.hidden = false;
  hint.textContent =
    active === "wren"
      ? "CAD render · illustrative propellers"
      : "Design reference · concept only";
  pressed("still");
}
async function show(mode) {
  controller?.abort();
  const task = (controller = new AbortController());
  try {
    model ??= viewer(canvas);
    if (!model || !window.DecompressionStream) throw Error();
    if (loaded !== active) {
      hint.textContent = "Loading geometry…";
      const res = await fetch(root + active + ".bin", { signal: task.signal });
      if (!res.ok) throw Error();
      const scene = await new Response(
        res.body.pipeThrough(new DecompressionStream("gzip")),
      ).json();
      if (task.signal.aborted) return;
      canvas.hidden = false;
      model.load(scene);
      loaded = active;
    }
    poster.hidden = true;
    canvas.hidden = el("camera").hidden = false;
    model.split(mode === "separate");
    pressed(mode);
    hint.textContent =
      mode === "separate"
        ? "Exploded study · spacing illustrative"
        : "Drag to orbit · scroll to zoom";
  } catch {
    if (!task.signal.aborted) {
      still();
      hint.textContent = "3D unavailable · open the design package for CAD";
    }
  }
}
function route() {
  const key = location.hash.slice(1);
  const edit = key === "editor";
  el("editor").hidden = !edit;
  el("collection").hidden = edit;
  if (edit) {
    controller?.abort();
    window.scrollTo(0, 0);
    return;
  }
  const found = designs.findIndex(([id]) => id === key);
  const i = found < 0 ? 1 : found;
  const [id, name, category, intro, version, kind, note] = designs[i];
  active = id;
  still();
  el("machine").textContent = name;
  el("intro").textContent = intro;
  el("discipline").textContent = category.toUpperCase() + "   /   0" + (i + 1);
  el("facts").textContent = version + "    ·    " + kind;
  el("evidence").textContent = note;
  el("kitLink").hidden = id !== "wren";
  el("package").textContent =
    id === "wren" ? "Explore Wren 4 ↗" : "Design notes ↗";
  el("package").href =
    "https://physide.org/" +
    (id === "wren"
      ? "package/wren-4"
      : "static/designs/robot-drafts/" + id + ".html");
  poster.src = root + id + ".webp";
  poster.alt = name + " design study";
  cards.forEach((card, j) =>
    card.setAttribute("aria-current", String(i === j)),
  );

  window.scrollTo(0, 0);
}
el("still").onclick = still;
el("inspect").onclick = () => show("inspect");
el("separate").onclick = () => show("separate");
el("near").onclick = () => model.zoom(0.82);
el("far").onclick = () => model.zoom(1.22);
el("homeView").onclick = () => {
  model.fit();
  pressed("inspect");
  hint.textContent = "Drag to orbit · scroll to zoom";
};
window.addEventListener("hashchange", route);
route();
