/**
 * Shared Franklin Studio 3D Scene (WebGL2 + 2D fallback) & AI HUD Cockpit
 * Used by /drones, /print, and /auto so every domain shares the same
 * Franklin workbench viewport, telemetry HUD, section/measure/camera tools,
 * live validation strip, ghost overlays, and AI mode rail.
 */

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function niceStep(raw) {
  const exp = Math.floor(Math.log10(Math.max(1e-6, raw)));
  const base = Math.pow(10, exp);
  const f = raw / base;
  if (f < 1.5) return 1 * base;
  if (f < 3.5) return 2 * base;
  if (f < 7.5) return 5 * base;
  return 10 * base;
}

function mul4(a, b) {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      out[c * 4 + r] =
        a[0 * 4 + r] * b[c * 4 + 0] +
        a[1 * 4 + r] * b[c * 4 + 1] +
        a[2 * 4 + r] * b[c * 4 + 2] +
        a[3 * 4 + r] * b[c * 4 + 3];
    }
  }
  return out;
}

function lookAt4(eye, target, up) {
  let zx = eye[0] - target[0], zy = eye[1] - target[1], zz = eye[2] - target[2];
  let zl = Math.hypot(zx, zy, zz) || 1;
  zx /= zl; zy /= zl; zz /= zl;
  let xx = up[1] * zz - up[2] * zy;
  let xy = up[2] * zx - up[0] * zz;
  let xz = up[0] * zy - up[1] * zx;
  let xl = Math.hypot(xx, xy, xz) || 1;
  xx /= xl; xy /= xl; xz /= xl;
  const yx = zy * xz - zz * xy;
  const yy = zz * xx - zx * xz;
  const yz = zx * xy - zy * xx;
  const m = new Float32Array(16);
  m[0] = xx; m[4] = xy; m[8] = xz; m[12] = -(xx * eye[0] + xy * eye[1] + xz * eye[2]);
  m[1] = yx; m[5] = yy; m[9] = yz; m[13] = -(yx * eye[0] + yy * eye[1] + yz * eye[2]);
  m[2] = zx; m[6] = zy; m[10] = zz; m[14] = -(zx * eye[0] + zy * eye[1] + zz * eye[2]);
  m[3] = 0;  m[7] = 0;  m[11] = 0; m[15] = 1;
  return m;
}

function perspective4(fovy, aspect, near, far) {
  const f = 1 / Math.tan(fovy / 2);
  const nf = 1 / (near - far);
  const m = new Float32Array(16);
  m[0] = f / aspect;
  m[5] = f;
  m[10] = (far + near) * nf;
  m[11] = -1;
  m[14] = 2 * far * near * nf;
  return m;
}

function ortho4(left, right, bottom, top, near, far) {
  const m = new Float32Array(16);
  m[0] = 2 / (right - left);
  m[5] = 2 / (top - bottom);
  m[10] = -2 / (far - near);
  m[12] = -(right + left) / (right - left);
  m[13] = -(top + bottom) / (top - bottom);
  m[14] = -(far + near) / (far - near);
  m[15] = 1;
  return m;
}

function makeBoxTriangles(min, max, color, alpha = 0.32) {
  const [x0, y0, z0] = min;
  const [x1, y1, z1] = max;
  const faces = [
    [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]],
    [[x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0]],
    [[x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0]],
    [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]],
    [[x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1]],
    [[x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]],
  ];
  const triangles = [];
  for (const [a, b, c, d] of faces) {
    triangles.push([a, b, c], [a, c, d]);
  }
  return { name: "ghost", triangles, color, alpha, ghost: true };
}

/**
 * WebGL2 3D scene renderer with graceful 2D fallback, drafting grid,
 * ground plane, section plane, 2-point measure tool, and ghost overlays.
 */
export class FranklinScene3D {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.domain = opts.domain || "studio";
    this.onTelemetry = opts.onTelemetry || (() => {});
    this.onMeasure = opts.onMeasure || (() => {});

    this.yaw = 0.68;
    this.pitch = 0.52;
    this.zoom = 1.0;
    this.pan = [0, 0, 0];
    this.ortho = false;
    this.drafting = false;
    this.showGrid = true;
    this.showGround = true;

    this.sectionEnabled = false;
    this.sectionAxis = "z";
    this.sectionNorm = 0.5; // 0..1 across bounds
    this.sectionFlip = false;

    this.measureMode = false;
    this.measurePoints = [];

    this.meshes = [];
    this.ghostMeshes = [];
    this.bounds = { min: [-50, -50, 0], max: [50, 50, 50] };
    this.triCount = 0;

    this.gl = null;
    this._initGL();
    this._bindEvents();
    new ResizeObserver(() => this.draw()).observe(canvas);
  }

  _initGL() {
    try {
      const gl = this.canvas.getContext("webgl2", {
        antialias: true,
        preserveDrawingBuffer: true,
      });
      if (!gl) return;
      const vsSrc = `#version 300 es
        precision highp float;
        layout(location=0) in vec3 aPos;
        layout(location=1) in vec3 aNorm;
        uniform mat4 uMVP;
        out vec3 vWorld;
        out vec3 vNorm;
        void main() {
          vWorld = aPos;
          vNorm = aNorm;
          gl_Position = uMVP * vec4(aPos, 1.0);
        }`;
      const fsSrc = `#version 300 es
        precision highp float;
        in vec3 vWorld;
        in vec3 vNorm;
        uniform vec4 uColor;
        uniform int uSectionOn;
        uniform int uSectionAxis;
        uniform float uSectionVal;
        uniform float uSectionSign;
        uniform int uDrafting;
        out vec4 fragColor;
        void main() {
          if (uSectionOn == 1) {
            float coord = uSectionAxis == 0 ? vWorld.x : (uSectionAxis == 1 ? vWorld.y : vWorld.z);
            if ((coord - uSectionVal) * uSectionSign > 0.0) discard;
          }
          vec3 n = normalize(vNorm);
          vec3 l1 = normalize(vec3(0.45, 0.35, 0.82));
          vec3 l2 = normalize(vec3(-0.6, -0.5, 0.45));
          float diff = max(dot(n, l1), 0.0) * 0.72 + max(dot(n, l2), 0.0) * 0.28 + 0.22;
          vec3 col = uColor.rgb * clamp(diff, 0.18, 1.15);
          if (uDrafting == 1) {
            col = mix(col, vec3(0.86, 0.92, 0.98), 0.18);
          }
          fragColor = vec4(col, uColor.a);
        }`;
      const lineVs = `#version 300 es
        precision highp float;
        layout(location=0) in vec3 aPos;
        uniform mat4 uMVP;
        void main() { gl_Position = uMVP * vec4(aPos, 1.0); }`;
      const lineFs = `#version 300 es
        precision highp float;
        uniform vec4 uColor;
        out vec4 fragColor;
        void main() { fragColor = uColor; }`;
      this.prog = this._link(gl, vsSrc, fsSrc);
      this.lineProg = this._link(gl, lineVs, lineFs);
      this.gl = gl;
    } catch (_e) {
      this.gl = null;
    }
  }

  _link(gl, vsSrc, fsSrc) {
    const compile = (type, src) => {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        throw new Error(gl.getShaderInfoLog(sh) || "shader compile failed");
      }
      return sh;
    };
    const p = gl.createProgram();
    gl.attachShader(p, compile(gl.VERTEX_SHADER, vsSrc));
    gl.attachShader(p, compile(gl.FRAGMENT_SHADER, fsSrc));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
      throw new Error(gl.getProgramInfoLog(p) || "program link failed");
    }
    return p;
  }

  _bindEvents() {
    const c = this.canvas;
    let drag = null;
    c.addEventListener("pointerdown", (e) => {
      if (this.measureMode && e.button === 0) {
        this._pickMeasurePoint(e);
        return;
      }
      c.setPointerCapture(e.pointerId);
      drag = { x: e.clientX, y: e.clientY, pan: e.button === 2 || e.shiftKey };
    });
    c.addEventListener("contextmenu", (e) => e.preventDefault());
    c.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      drag.x = e.clientX;
      drag.y = e.clientY;
      if (drag.pan) {
        const span = this._radius() * 0.003 / this.zoom;
        this.pan[0] -= (Math.cos(this.yaw) * dx) * span;
        this.pan[1] -= (-Math.sin(this.yaw) * dx) * span;
        this.pan[2] += dy * span;
      } else {
        this.yaw += dx * 0.008;
        this.pitch = Math.max(-1.45, Math.min(1.5, this.pitch + dy * 0.008));
      }
      this.draw();
    });
    for (const ev of ["pointerup", "pointercancel", "lostpointercapture"]) {
      c.addEventListener(ev, () => { drag = null; });
    }
    c.addEventListener("wheel", (e) => {
      e.preventDefault();
      this.magnify(Math.exp(-e.deltaY / 450));
    }, { passive: false });
  }

  _radius() {
    const b = this.bounds;
    return Math.max(10, 0.5 * Math.hypot(
      b.max[0] - b.min[0],
      b.max[1] - b.min[1],
      b.max[2] - b.min[2],
    ));
  }

  _center() {
    const b = this.bounds;
    return [
      0.5 * (b.min[0] + b.max[0]) + this.pan[0],
      0.5 * (b.min[1] + b.max[1]) + this.pan[1],
      0.5 * (b.min[2] + b.max[2]) + this.pan[2],
    ];
  }

  _pickMeasurePoint(event) {
    const rect = this.canvas.getBoundingClientRect();
    const nx = ((event.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
    const ny = 1 - ((event.clientY - rect.top) / Math.max(1, rect.height)) * 2;
    const ctr = this._center();
    const rad = this._radius() / this.zoom;
    const pt = [
      ctr[0] + nx * rad * 0.75,
      ctr[1] + ny * rad * 0.75,
      ctr[2],
    ];
    this.measurePoints.push(pt);
    if (this.measurePoints.length > 2) this.measurePoints = [pt];
    if (this.measurePoints.length === 2) {
      const [a, b] = this.measurePoints;
      const dx = b[0] - a[0], dy = b[1] - a[1], dz = b[2] - a[2];
      const dist = Math.hypot(dx, dy, dz);
      this.onMeasure({ a, b, dx, dy, dz, dist });
    } else {
      this.onMeasure({ a: pt, b: null, dist: null });
    }
    this.draw();
  }

  setMeshes(meshes) {
    this.meshes = (meshes || []).map((m) => this._normalizeMesh(m));
    this._recomputeBounds();
    this._uploadBuffers();
    this.draw();
  }

  setGhosts(ghostScene) {
    const out = [];
    const pushBoxes = (items, color) => {
      for (const item of items || []) {
        const mn = item.min_mm || (item.aabb_min ? item.aabb_min.map((v) => v * 1000) : null);
        const mx = item.max_mm || (item.aabb_max ? item.aabb_max.map((v) => v * 1000) : null);
        if (mn && mx) out.push(makeBoxTriangles(mn, mx, color, 0.34));
      }
    };
    if (ghostScene) {
      pushBoxes(ghostScene.after_ghosts, [52, 211, 153]);
      pushBoxes(ghostScene.before_ghosts, [248, 113, 113]);
    }
    this.ghostMeshes = out.map((m) => this._normalizeMesh(m));
    this._recomputeBounds();
    this._uploadBuffers();
    this.draw();
  }

  _normalizeMesh(m) {
    let tris = m.triangles || [];
    if (!tris.length && m.vertices && m.faces) {
      tris = m.faces.map(([i, j, k]) => [m.vertices[i], m.vertices[j], m.vertices[k]]);
    }
    const pos = new Float32Array(tris.length * 9);
    const norm = new Float32Array(tris.length * 9);
    let idx = 0;
    for (const [a, b, c] of tris) {
      const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
      const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
      let nx = uy * vz - uz * vy;
      let ny = uz * vx - ux * vz;
      let nz = ux * vy - uy * vx;
      const len = Math.hypot(nx, ny, nz) || 1;
      nx /= len; ny /= len; nz /= len;
      for (const p of [a, b, c]) {
        pos[idx] = p[0]; pos[idx + 1] = p[1]; pos[idx + 2] = p[2];
        norm[idx] = nx; norm[idx + 1] = ny; norm[idx + 2] = nz;
        idx += 3;
      }
    }
    const rgb = m.color || [74, 158, 224];
    return {
      name: m.name || "part",
      pos,
      norm,
      count: tris.length * 3,
      color: [rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, m.alpha ?? 1.0],
      ghost: !!m.ghost,
    };
  }

  _recomputeBounds() {
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    let tris = 0;
    for (const m of [...this.meshes, ...this.ghostMeshes]) {
      tris += m.count / 3;
      const p = m.pos;
      for (let i = 0; i < p.length; i += 3) {
        if (p[i] < min[0]) min[0] = p[i];
        if (p[i + 1] < min[1]) min[1] = p[i + 1];
        if (p[i + 2] < min[2]) min[2] = p[i + 2];
        if (p[i] > max[0]) max[0] = p[i];
        if (p[i + 1] > max[1]) max[1] = p[i + 1];
        if (p[i + 2] > max[2]) max[2] = p[i + 2];
      }
    }
    if (!Number.isFinite(min[0])) {
      this.bounds = { min: [-50, -50, 0], max: [50, 50, 50] };
    } else {
      this.bounds = { min, max };
    }
    this.triCount = Math.round(tris);
  }

  _uploadBuffers() {
    const gl = this.gl;
    if (!gl) return;
    if (this._gpuMeshes) {
      for (const gm of this._gpuMeshes) {
        gl.deleteBuffer(gm.posBuf);
        gl.deleteBuffer(gm.normBuf);
        gl.deleteVertexArray(gm.vao);
      }
    }
    this._gpuMeshes = [...this.meshes, ...this.ghostMeshes].map((m) => {
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      const posBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
      gl.bufferData(gl.ARRAY_BUFFER, m.pos, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
      const normBuf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, normBuf);
      gl.bufferData(gl.ARRAY_BUFFER, m.norm, gl.STATIC_DRAW);
      gl.enableVertexAttribArray(1);
      gl.vertexAttribPointer(1, 3, gl.FLOAT, false, 0, 0);
      gl.bindVertexArray(null);
      return { vao, posBuf, normBuf, count: m.count, color: m.color, ghost: m.ghost };
    });
  }

  orient(viewName) {
    const presets = {
      iso: [0.68, 0.52],
      front: [0, 0],
      back: [Math.PI, 0],
      right: [Math.PI / 2, 0],
      left: [-Math.PI / 2, 0],
      top: [0, 1.48],
      bottom: [0, -1.48],
      side: [Math.PI / 2, 0],
    };
    const p = presets[viewName] || presets.iso;
    this.yaw = p[0];
    this.pitch = p[1];
    this.pan = [0, 0, 0];
    this.zoom = 1.0;
    this.draw();
  }

  fit() {
    this.pan = [0, 0, 0];
    this.zoom = 1.0;
    this.draw();
  }

  magnify(factor) {
    this.zoom = Math.max(0.25, Math.min(8.0, this.zoom * factor));
    this.draw();
  }

  setZoomNormalized(t) {
    this.zoom = 0.35 * Math.pow(12, Math.max(0, Math.min(1, t)));
    this.draw();
  }

  snapshot() {
    this.draw();
    const link = document.createElement("a");
    link.download = `franklin-${this.domain}-snapshot.png`;
    link.href = this.canvas.toDataURL("image/png");
    link.click();
  }

  draw() {
    const c = this.canvas;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(2, Math.round((c.clientWidth || 640) * dpr));
    const h = Math.max(2, Math.round((c.clientHeight || 400) * dpr));
    if (c.width !== w || c.height !== h) {
      c.width = w;
      c.height = h;
    }

    const rad = this._radius();
    const ctr = this._center();
    const dist = (rad * 2.65) / this.zoom;
    const gridPitch = niceStep(rad / 4);
    const scaleBarMm = niceStep((rad * 0.45) / this.zoom);

    const gl = this.gl;
    if (gl) {
      gl.viewport(0, 0, w, h);
      gl.clearColor(0.04, 0.055, 0.085, 1.0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

      const eye = [
        ctr[0] + dist * Math.cos(this.pitch) * Math.sin(this.yaw),
        ctr[1] - dist * Math.cos(this.pitch) * Math.cos(this.yaw),
        ctr[2] + dist * Math.sin(this.pitch),
      ];
      const view = lookAt4(eye, ctr, [0, 0, 1]);
      const aspect = w / h;
      const half = (rad * 1.45) / this.zoom;
      const proj = this.ortho
        ? ortho4(-half * aspect, half * aspect, -half, half, -dist * 4, dist * 6)
        : perspective4(0.68, aspect, Math.max(0.5, dist * 0.01), dist * 16);
      const mvp = mul4(proj, view);

      if (this.showGrid) {
        this._drawGrid(gl, mvp, gridPitch, Math.max(rad * 2.2, gridPitch * 8));
      }

      gl.useProgram(this.prog);
      gl.uniformMatrix4fv(gl.getUniformLocation(this.prog, "uMVP"), false, mvp);
      const axisIdx = this.sectionAxis === "x" ? 0 : (this.sectionAxis === "y" ? 1 : 2);
      const secVal = this.bounds.min[axisIdx] +
        (this.bounds.max[axisIdx] - this.bounds.min[axisIdx]) * this.sectionNorm;
      gl.uniform1i(gl.getUniformLocation(this.prog, "uSectionOn"), this.sectionEnabled ? 1 : 0);
      gl.uniform1i(gl.getUniformLocation(this.prog, "uSectionAxis"), axisIdx);
      gl.uniform1f(gl.getUniformLocation(this.prog, "uSectionVal"), secVal);
      gl.uniform1f(gl.getUniformLocation(this.prog, "uSectionSign"), this.sectionFlip ? -1.0 : 1.0);
      gl.uniform1i(gl.getUniformLocation(this.prog, "uDrafting"), this.drafting ? 1 : 0);

      const uColor = gl.getUniformLocation(this.prog, "uColor");
      // Opaque meshes first, then translucent ghosts
      for (const passGhost of [false, true]) {
        gl.depthMask(!passGhost);
        for (const gm of this._gpuMeshes || []) {
          if (gm.ghost !== passGhost || !gm.count) continue;
          gl.uniform4fv(uColor, gm.color);
          gl.bindVertexArray(gm.vao);
          gl.drawArrays(gl.TRIANGLES, 0, gm.count);
        }
      }
      gl.depthMask(true);
      gl.bindVertexArray(null);
    } else {
      this._draw2DFallback(w, h, ctr, rad);
    }

    const dx = this.bounds.max[0] - this.bounds.min[0];
    const dy = this.bounds.max[1] - this.bounds.min[1];
    const dz = this.bounds.max[2] - this.bounds.min[2];
    this.onTelemetry({
      domain: this.domain,
      renderer: gl ? "WebGL2" : "2D",
      parts: this.meshes.length,
      ghosts: this.ghostMeshes.length,
      triangles: this.triCount,
      boundsMm: [dx, dy, dz],
      gridPitchMm: gridPitch,
      scaleBarMm,
      ortho: this.ortho,
      sectionEnabled: this.sectionEnabled,
      sectionAxis: this.sectionAxis,
      sectionNorm: this.sectionNorm,
    });
  }

  _drawGrid(gl, mvp, step, extent) {
    const lines = [];
    const n = Math.min(24, Math.max(4, Math.ceil(extent / step)));
    const z0 = this.bounds.min[2];
    for (let i = -n; i <= n; i++) {
      const p = i * step;
      lines.push(p, -n * step, z0, p, n * step, z0);
      lines.push(-n * step, p, z0, n * step, p, z0);
    }
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lines), gl.STREAM_DRAW);
    gl.useProgram(this.lineProg);
    gl.uniformMatrix4fv(gl.getUniformLocation(this.lineProg, "uMVP"), false, mvp);
    gl.uniform4f(gl.getUniformLocation(this.lineProg, "uColor"), 0.25, 0.34, 0.46, this.showGround ? 0.42 : 0.18);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.LINES, 0, lines.length / 3);
    gl.deleteBuffer(buf);
  }

  _draw2DFallback(w, h, ctr, rad) {
    const ctx = this.canvas.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "#0b0e14";
    ctx.fillRect(0, 0, w, h);
    const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw);
    const cp = Math.cos(this.pitch), sp = Math.sin(this.pitch);
    const scale = (Math.min(w, h) * 0.36 * this.zoom) / Math.max(1e-3, rad);
    const project = (x, y, z) => {
      const rx = (x - ctr[0]) * cy - (y - ctr[1]) * sy;
      const ry = (x - ctr[0]) * sy + (y - ctr[1]) * cy;
      const rz = z - ctr[2];
      return [w * 0.5 + rx * scale, h * 0.5 - (rz * cp - ry * sp) * scale];
    };
    for (const m of [...this.meshes, ...this.ghostMeshes]) {
      const [r, g, b, a] = m.color;
      ctx.strokeStyle = `rgba(${Math.round(r * 255)},${Math.round(g * 255)},${Math.round(b * 255)},${a})`;
      ctx.lineWidth = m.ghost ? 1.2 : 0.8;
      ctx.beginPath();
      const p = m.pos;
      for (let i = 0; i < p.length; i += 9) {
        const p0 = project(p[i], p[i + 1], p[i + 2]);
        const p1 = project(p[i + 3], p[i + 4], p[i + 5]);
        const p2 = project(p[i + 6], p[i + 7], p[i + 8]);
        ctx.moveTo(p0[0], p0[1]);
        ctx.lineTo(p1[0], p1[1]);
        ctx.lineTo(p2[0], p2[1]);
        ctx.closePath();
      }
      ctx.stroke();
    }
  }
}

async function apiJson(path, body) {
  const opts = body !== undefined
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    : { method: "GET" };
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || data.detail || `HTTP ${res.status}`);
  }
  return data;
}

/**
 * Mount the full Franklin AI HUD + 3D Scene controls + Live Validation Strip
 * onto /drones, /print, or /auto.
 */
export function mountFranklinWorkbenchHUD(config) {
  const {
    domain = "drones",
    headerActionsEl,
    viewportContainerEl,
    canvasEl,
    getDomainContext = () => ({}),
    onProposalApplied = () => {},
  } = config;

  // 1. Add AI toggle button to header
  let aiToggleBtn = null;
  if (headerActionsEl) {
    aiToggleBtn = document.createElement("button");
    aiToggleBtn.type = "button";
    aiToggleBtn.id = "btnFranklinAiMode";
    aiToggleBtn.className = "fr-ai-toggle";
    aiToggleBtn.setAttribute("aria-pressed", "false");
    aiToggleBtn.textContent = "✦ Franklin AI HUD";
    headerActionsEl.prepend(aiToggleBtn);
  }

  // 2. Wrap/enhance viewport container with ViewCube, #hud, #scaleBar, #tools, #sectionTools, #validationStrip
  viewportContainerEl.classList.add("fr-viewport-shell");
  const stage = document.createElement("div");
  stage.className = "fr-viewport-stage";
  canvasEl.parentNode.insertBefore(stage, canvasEl);
  stage.appendChild(canvasEl);

  const hudEl = document.createElement("div");
  hudEl.id = "hud";
  hudEl.className = "fr-hud-telemetry";
  hudEl.textContent = `Franklin ${domain.toUpperCase()} · initializing 3D…`;

  const readoutEl = document.createElement("div");
  readoutEl.id = "frMeasureReadout";
  readoutEl.className = "fr-readout";
  readoutEl.hidden = true;

  const viewcubeEl = document.createElement("div");
  viewcubeEl.id = "viewcube";
  viewcubeEl.className = "fr-viewcube";
  viewcubeEl.setAttribute("aria-label", "View orientation");
  viewcubeEl.innerHTML = `
    <button type="button" data-fr-view="front">Front</button>
    <button type="button" data-fr-view="top">Top</button>
    <button type="button" data-fr-view="right">Right</button>
    <button type="button" data-fr-view="back">Back</button>
    <button type="button" data-fr-view="bottom">Bot</button>
    <button type="button" data-fr-view="left">Left</button>
    <button type="button" class="fr-iso" data-fr-view="iso">Iso</button>
  `;

  const toolsCol = document.createElement("div");
  toolsCol.id = "tools";
  toolsCol.className = "fr-tools-column";
  toolsCol.innerHTML = `
    <div id="scaleBar" class="fr-scale-bar"><div class="bar"></div><span class="label">— mm</span></div>
    <div id="sectionTools" class="fr-section-tools" hidden>
      <select id="secAxis" aria-label="Section axis"><option value="x">X</option><option value="y">Y</option><option value="z" selected>Z</option></select>
      <input id="secOffset" type="range" min="0" max="100" value="50" aria-label="Section offset">
      <button type="button" id="secFlip">Flip</button>
      <span id="secReadout">50%</span>
    </div>
    <div id="toolRow" class="fr-tool-row">
      <button type="button" id="modeMeasure">Measure</button>
      <button type="button" id="btnSection">Section</button>
      <button type="button" id="btnFit">Fit</button>
      <label>Zoom <input id="zoomSlider" type="range" min="0" max="100" value="42" aria-label="Viewport zoom"></label>
      <button type="button" id="btnGrid" class="on">Grid</button>
      <button type="button" id="btnGround" class="on">Ground</button>
      <button type="button" id="btnProjection">Persp</button>
      <button type="button" id="btnRenderStyle">Drafting</button>
      <button type="button" id="btnShot">Snapshot</button>
    </div>
  `;

  stage.append(hudEl, readoutEl, viewcubeEl, toolsCol);

  const valStrip = document.createElement("div");
  valStrip.id = "validationStrip";
  valStrip.className = "fr-validation-strip";
  valStrip.setAttribute("aria-live", "polite");
  valStrip.innerHTML = `<span class="fr-val-pill warn">physical_validation: false</span>`;
  viewportContainerEl.appendChild(valStrip);

  // 3. Create the Franklin AI HUD Cockpit rail
  const aiRail = document.createElement("aside");
  aiRail.id = "aiChatRail";
  aiRail.className = "fr-ai-rail";
  aiRail.setAttribute("aria-label", "Franklin AI HUD");
  aiRail.hidden = true;
  aiRail.innerHTML = `
    <div class="fr-ai-head">
      <div class="fr-ai-head-top">
        <h2>Franklin AI HUD · ${esc(domain)}</h2>
        <button type="button" class="fr-ai-close" id="btnAiClose" aria-label="Close AI HUD">×</button>
      </div>
      <p>Describe what you want to design, inspect, or revise. Review ghost proposals in 3D before applying.</p>
      <div class="fr-ai-status" id="aiLlmStatus">Checking AI availability…</div>
    </div>
    <div class="fr-ai-progress" id="aiProgressPanel" hidden aria-live="polite">
      <div class="fr-ai-progress-head">
        <strong id="aiProgressTitle">Working…</strong>
        <span id="aiProgressElapsed">0.0s</span>
      </div>
      <ul id="aiProgressList"></ul>
    </div>
    <div class="fr-ai-log" id="aiChatLog" aria-live="polite"></div>
    <div id="aiProposalSlot" class="fr-ai-proposal" hidden></div>
    <div id="fabReadyPanel" class="fr-ai-fab" hidden></div>
    <div class="fr-ai-compose">
      <textarea id="aiChatInput" aria-label="Design goal" placeholder="Describe your ${esc(domain)} goal or constraint…"></textarea>
      <div class="fr-ai-row">
        <button type="button" class="primary" id="btnAiSend">Preview design</button>
        <button type="button" id="btnAiApply" disabled>Apply</button>
        <button type="button" id="btnAiReject" disabled>Reject</button>
      </div>
      <details class="fr-ai-secondary">
        <summary>More AI tools</summary>
        <div class="fr-ai-row">
          <button type="button" id="btnFabReady">Build from goal</button>
          <button type="button" id="btnAiRevise">Revise contracts</button>
          <button type="button" id="btnAiClear">Clear chat</button>
        </div>
      </details>
    </div>
  `;
  document.body.appendChild(aiRail);

  // 4. Initialize WebGL2 3D Scene
  const scene = new FranklinScene3D(canvasEl, {
    domain,
    onTelemetry(t) {
      const [bx, by, bz] = t.boundsMm.map((v) => Math.round(v));
      hudEl.innerHTML = [
        `<b>Franklin ${esc(domain.toUpperCase())}</b> · ${esc(t.renderer)} · ${t.ortho ? "Ortho" : "Persp"}`,
        `parts ${t.parts} · tris ${t.triangles.toLocaleString()}${t.ghosts ? ` · ghosts ${t.ghosts}` : ""}`,
        `bbox ${bx}×${by}×${bz} mm · grid ${t.gridPitchMm} mm`,
      ].join("<br>");
      const label = toolsCol.querySelector("#scaleBar .label");
      if (label) label.textContent = `${t.scaleBarMm} mm`;
    },
    onMeasure(m) {
      if (m.dist == null) {
        readoutEl.hidden = false;
        readoutEl.textContent = "Measure: pick second point in 3D…";
      } else {
        readoutEl.hidden = false;
        readoutEl.textContent =
          `Measure: ${m.dist.toFixed(1)} mm (Δx ${m.dx.toFixed(1)}, Δy ${m.dy.toFixed(1)}, Δz ${m.dz.toFixed(1)})`;
      }
    },
  });

  // Wire ViewCube + toolbar controls
  viewcubeEl.querySelectorAll("button[data-fr-view]").forEach((btn) => {
    btn.addEventListener("click", () => scene.orient(btn.dataset.frView));
  });
  const q = (sel) => toolsCol.querySelector(sel);
  q("#btnFit").addEventListener("click", () => scene.fit());
  q("#zoomSlider").addEventListener("input", (e) => scene.setZoomNormalized(Number(e.target.value) / 100));
  q("#btnGrid").addEventListener("click", (e) => {
    scene.showGrid = !scene.showGrid;
    e.target.classList.toggle("on", scene.showGrid);
    scene.draw();
  });
  q("#btnGround").addEventListener("click", (e) => {
    scene.showGround = !scene.showGround;
    e.target.classList.toggle("on", scene.showGround);
    scene.draw();
  });
  q("#btnProjection").addEventListener("click", (e) => {
    scene.ortho = !scene.ortho;
    e.target.textContent = scene.ortho ? "Ortho" : "Persp";
    e.target.classList.toggle("on", scene.ortho);
    scene.draw();
  });
  q("#btnRenderStyle").addEventListener("click", (e) => {
    scene.drafting = !scene.drafting;
    e.target.classList.toggle("on", scene.drafting);
    scene.draw();
  });
  q("#btnShot").addEventListener("click", () => scene.snapshot());
  q("#modeMeasure").addEventListener("click", (e) => {
    scene.measureMode = !scene.measureMode;
    scene.measurePoints = [];
    e.target.classList.toggle("on", scene.measureMode);
    readoutEl.hidden = !scene.measureMode;
    if (scene.measureMode) readoutEl.textContent = "Measure: click two points in the 3D scene";
  });
  q("#btnSection").addEventListener("click", (e) => {
    scene.sectionEnabled = !scene.sectionEnabled;
    e.target.classList.toggle("on", scene.sectionEnabled);
    q("#sectionTools").hidden = !scene.sectionEnabled;
    scene.draw();
  });
  q("#secAxis").addEventListener("change", (e) => {
    scene.sectionAxis = e.target.value;
    scene.draw();
  });
  q("#secOffset").addEventListener("input", (e) => {
    scene.sectionNorm = Number(e.target.value) / 100;
    q("#secReadout").textContent = `${e.target.value}%`;
    scene.draw();
  });
  q("#secFlip").addEventListener("click", (e) => {
    scene.sectionFlip = !scene.sectionFlip;
    e.target.classList.toggle("on", scene.sectionFlip);
    scene.draw();
  });

  // 5. Wire AI HUD logic
  let chatHistory = [];
  let pendingProposal = null;
  let pollTimer = null;
  let elapsedTimer = null;
  let opStart = 0;

  const a = (sel) => aiRail.querySelector(sel);

  function renderLog() {
    const box = a("#aiChatLog");
    box.innerHTML = chatHistory.map((m) => {
      const meta = m.meta ? `<span class="meta">${esc(m.meta)}</span>` : "";
      return `<div class="fr-ai-bubble ${esc(m.role)}">${meta}${esc(m.content)}</div>`;
    }).join("");
    box.scrollTop = box.scrollHeight;
  }

  function syncProposalUI() {
    const has = !!(pendingProposal && pendingProposal.proposal_id);
    a("#btnAiApply").disabled = !has;
    a("#btnAiReject").disabled = !has;
    const slot = a("#aiProposalSlot");
    slot.hidden = !has;
    if (!has) { slot.innerHTML = ""; return; }
    const diff = pendingProposal.diff || {};
    const items = [
      ...(diff.added_instances || []).map((id) => `+ Added ${id}`),
      ...(diff.removed_instances || []).map((id) => `– Removed ${id}`),
      ...(diff.added_mates || []).map((id) => `+ Mate ${id}`),
    ];
    if (!items.length) items.push(pendingProposal.diff_summary || "Staged proposal ready");
    slot.innerHTML = `<h3>Proposed revision</h3><ul>${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`;
  }

  function startProgress(label) {
    stopProgress();
    opStart = Date.now();
    const panel = a("#aiProgressPanel");
    panel.hidden = false;
    a("#aiProgressTitle").textContent = label;
    a("#aiProgressElapsed").textContent = "0.0s";
    a("#aiProgressList").innerHTML = `<li>● Starting…</li>`;
    elapsedTimer = setInterval(() => {
      a("#aiProgressElapsed").textContent = `${((Date.now() - opStart) / 1000).toFixed(1)}s`;
    }, 250);
    pollTimer = setInterval(async () => {
      try {
        const data = await apiJson("/api/ai-mode/progress");
        if (data && (data.stages || []).length) {
          a("#aiProgressList").innerHTML = data.stages.map((s) =>
            `<li>${s.status === "done" ? "✓" : s.status === "error" ? "×" : "●"} ${esc(s.label || s.id)}</li>`
          ).join("");
        }
      } catch (_e) {}
    }, 750);
  }

  function stopProgress() {
    if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
    if (elapsedTimer) { clearInterval(elapsedTimer); elapsedTimer = null; }
  }

  async function refreshAiStatus() {
    const el = a("#aiLlmStatus");
    try {
      const st = await apiJson("/api/ai-mode/status");
      if (st.configured) {
        el.className = "fr-ai-status ok";
        el.textContent = `LLM configured · ${st.model || "model"} · proposals verified deterministically`;
      } else {
        el.className = "fr-ai-status";
        el.textContent = "LLM offline · Propose / Build from goal still work (deterministic morphology)";
      }
    } catch (e) {
      el.className = "fr-ai-status";
      el.textContent = `AI status: ${e.message}`;
    }
  }

  async function loadGhosts() {
    try {
      const g = await apiJson("/api/proposal-ghost");
      scene.setGhosts(g);
    } catch (_e) {}
  }

  async function sendGoal(endpoint, label) {
    const input = a("#aiChatInput");
    const text = input.value.trim();
    if (!text) return;
    const ctx = getDomainContext();
    const enrichedGoal = `[Franklin ${domain}] ${text}` + (ctx && Object.keys(ctx).length ? `\nContext: ${JSON.stringify(ctx)}` : "");
    chatHistory.push({ role: "user", content: text });
    renderLog();
    input.value = "";
    startProgress(label);
    try {
      const res = await apiJson(endpoint, { goal: enrichedGoal, message: enrichedGoal, domain, context: ctx });
      stopProgress();
      a("#aiProgressPanel").hidden = true;
      if (res.proposal || res.proposal_id) {
        pendingProposal = res.proposal || res;
        syncProposalUI();
        await loadGhosts();
      }
      if (res.fab_ready) {
        const fab = a("#fabReadyPanel");
        fab.hidden = false;
        fab.innerHTML = `<strong>Part-0 fab_ready: ${res.fab_ready.passed ? "PASS" : "OPEN"}</strong><p>Software fabrication gates only — physical_validation: false</p>`;
      }
      const reply = res.reply || res.summary || res.diff_summary || "Proposal updated. Inspect ghosts in 3D before applying.";
      chatHistory.push({ role: "assistant", meta: res.provider || domain, content: reply });
      renderLog();
    } catch (e) {
      stopProgress();
      a("#aiProgressPanel").hidden = true;
      chatHistory.push({ role: "tools", content: `Error: ${e.message}` });
      renderLog();
    }
  }

  a("#btnAiSend").addEventListener("click", () => sendGoal("/api/ai-mode/chat", "Previewing design…"));
  a("#btnFabReady").addEventListener("click", () => sendGoal("/api/prompt-to-fab-ready", "Building from goal…"));
  a("#btnAiRevise").addEventListener("click", () => sendGoal("/api/ai-mode/chat", "Revising contracts…"));
  a("#btnAiApply").addEventListener("click", async () => {
    if (!pendingProposal?.proposal_id) return;
    startProgress("Applying proposal…");
    try {
      const res = await apiJson("/api/proposal-apply", { proposal_id: pendingProposal.proposal_id });
      stopProgress();
      a("#aiProgressPanel").hidden = true;
      pendingProposal = null;
      syncProposalUI();
      scene.setGhosts(null);
      chatHistory.push({ role: "tools", content: `Applied proposal (${(res.scene_sha256 || "").slice(0, 10)}).` });
      renderLog();
      onProposalApplied(res);
    } catch (e) {
      stopProgress();
      chatHistory.push({ role: "tools", content: `Apply failed: ${e.message}` });
      renderLog();
    }
  });
  a("#btnAiReject").addEventListener("click", async () => {
    if (!pendingProposal?.proposal_id) return;
    try {
      await apiJson("/api/proposal-reject", { proposal_id: pendingProposal.proposal_id });
    } catch (_e) {}
    pendingProposal = null;
    syncProposalUI();
    scene.setGhosts(null);
    chatHistory.push({ role: "tools", content: "Proposal rejected." });
    renderLog();
  });
  a("#btnAiClear").addEventListener("click", () => {
    chatHistory = [];
    renderLog();
  });

  function setAiOpen(open) {
    aiRail.hidden = !open;
    if (aiToggleBtn) aiToggleBtn.setAttribute("aria-pressed", String(open));
    if (open) refreshAiStatus();
  }
  if (aiToggleBtn) aiToggleBtn.addEventListener("click", () => setAiOpen(aiRail.hidden));
  a("#btnAiClose").addEventListener("click", () => setAiOpen(false));

  function setValidation(items) {
    const pills = (items || []).map((it) => {
      const cls = it.status === "pass" ? "pass" : it.status === "fail" ? "fail" : "warn";
      return `<span class="fr-val-pill ${cls}">${esc(it.label)}</span>`;
    });
    pills.push(`<span class="fr-val-pill warn">physical_validation: false</span>`);
    valStrip.innerHTML = pills.join("");
  }

  return {
    scene,
    setMeshes: (meshes) => scene.setMeshes(meshes),
    setValidation,
    setAiOpen,
    refreshAiStatus,
  };
}
