// Orthographic software rasterizer. Depth is interpolated per pixel so that
// intersecting triangles and holes remain visible without requiring WebGL.
export function viewer(canvas) {
  const ctx = canvas.getContext("2d"),
    W = canvas.width,
    H = canvas.height;
  const image = ctx.createImageData(W, H),
    depth = new Float32Array(W * H);
  let yaw = 0.57,
    pitch = 0.68,
    zoom = 1,
    lines = false,
    scene = [],
    scheduled = false;
  function paint() {
    scheduled = false;
    image.data.fill(0);
    depth.fill(-Infinity);
    const c = Math.cos(yaw),
      s = Math.sin(yaw),
      a = Math.cos(pitch),
      b = Math.sin(pitch);
    let l = Infinity,
      r = -Infinity,
      t = Infinity,
      bottom = -Infinity;
    const objects = scene.map((obj) => ({
      ...obj,
      vertices: obj.vertices.map(([x, y, z]) => {
        const u = x * c - y * s,
          v = (x * s + y * c) * b - z * a;
        l = Math.min(l, u);
        r = Math.max(r, u);
        t = Math.min(t, v);
        bottom = Math.max(bottom, v);
        return [u, v, (x * s + y * c) * a + z * b];
      }),
    }));
    const scale = zoom * 0.82 * Math.min(W / (r - l), H / (bottom - t));
    for (const {
      vertices,
      faces,
      color = [56, 122, 223],
      overlay,
      finish,
    } of objects) {
      for (const p of vertices) {
        p[0] = W / 2 + (p[0] - (l + r) / 2) * scale;
        p[1] = H / 2 + (p[1] - (t + bottom) / 2) * scale;
        p[2] *= scale;
      }
      const normals = finish ? vertices.map(() => [0, 0, 0]) : null;
      if (normals)
        for (const [i, j, k] of faces) {
          const [x, y, z] = vertices[i],
            [X, Y, Z] = vertices[j],
            [a, b, c] = vertices[k];
          const u = (Y - y) * (c - z) - (Z - z) * (b - y),
            v = (Z - z) * (a - x) - (X - x) * (c - z),
            w = (X - x) * (b - y) - (Y - y) * (a - x);
          const len = Math.hypot(u, v, w) || 1;
          for (const index of [i, j, k]) {
            const n = normals[index];
            n[0] += u / len;
            n[1] += v / len;
            n[2] += w / len;
          }
        }
      for (const [i, j, k] of faces) {
        const [x, y, z] = vertices[i],
          [x1, y1, z1] = vertices[j],
          [x2, y2, z2] = vertices[k];
        const u = x1 - x,
          v = y1 - y,
          q = z1 - z,
          m = x2 - x,
          n = y2 - y,
          o = z2 - z;
        const nz = u * n - v * m;
        if (nz < 1e-7) continue;
        const nx = v * o - q * n,
          ny = q * m - u * o;
        const lighting =
          0.78 +
          (0.48 * (-0.35 * nx - 0.76 * ny + 0.46 * nz)) /
            Math.hypot(nx, ny, nz);
        const minX = Math.max(0, Math.ceil(Math.min(x, x1, x2))),
          maxX = Math.min(W - 1, Math.max(x, x1, x2)),
          maxY = Math.min(H - 1, Math.max(y, y1, y2));
        for (
          let Y = Math.max(0, Math.ceil(Math.min(y, y1, y2)));
          Y <= maxY;
          Y++
        )
          for (let X = minX; X <= maxX; X++) {
            const f = ((X - x) * n - (Y - y) * m) / nz,
              g = ((Y - y) * u - (X - x) * v) / nz;
            if (f < 0 || g < 0 || f + g > 1) continue;
            const Z = z + q * f + o * g + (overlay ? 100000 : 0),
              idx = Y * W + X;
            if (depth[idx] > Z) continue;
            depth[idx] = Z;
            let shade = lighting,
              glint = 0;
            if (normals) {
              const A = normals[i],
                B = normals[j],
                C = normals[k],
                e = 1 - f - g;
              const N = A[0] * e + B[0] * f + C[0] * g,
                M = A[1] * e + B[1] * f + C[1] * g,
                P = A[2] * e + B[2] * f + C[2] * g;
              const len = Math.hypot(N, M, P) || 1;
              shade = 0.78 + (0.49 * (-0.36 * N - 0.85 * M + 0.37 * P)) / len;
              const reflect = (-2 * M * P) / (len * len);
              glint =
                54 * Math.pow(1 - Math.min(1, Math.abs(P / len)), 3) +
                56 * Math.exp(-Math.pow((reflect - 0.73) * 8, 2)) +
                16 * Math.max(0, reflect);
              if (finish === "glass") glint += 24 * Math.max(0, reflect);
            }
            if (lines && Math.min(f, g, 1 - f - g) < 0.018) {
              shade = 0.32;
              glint = 0;
            }
            for (let channel = 0; channel < 3; channel++)
              image.data[idx * 4 + channel] = color[channel] * shade + glint;
            image.data[idx * 4 + 3] = 255;
          }
      }
    }
    // Depth discontinuities darken recesses and the edges of overlapping parts.
    for (let y = 6; y < H - 6; y++)
      for (let x = 6; x < W - 6; x++) {
        const i = y * W + x,
          z = depth[i];
        if (z === -Infinity) continue;
        let occ = 0;
        for (const off of [-6, 6, -6 * W, 6 * W, -2, 2, -2 * W, 2 * W])
          if (depth[i + off] > z + 8) occ++;
        if (occ)
          for (let j = 0; j < 3; j++) image.data[4 * i + j] *= 1 - occ * 0.064;
      }
    ctx.putImageData(image, 0, 0);
  }
  function redraw() {
    if (!scheduled) {
      scheduled = true;
      requestAnimationFrame(paint);
    }
  }
  canvas.onpointerdown = (e) => canvas.setPointerCapture(e.pointerId);
  canvas.onpointermove = (e) => {
    if (canvas.hasPointerCapture(e.pointerId)) {
      yaw += e.movementX * 0.009;
      pitch = Math.max(
        -Math.PI / 2,
        Math.min(Math.PI / 2, pitch + e.movementY * 0.009),
      );
      redraw();
    }
  };
  function magnify(factor) {
    zoom = Math.min(8, Math.max(0.25, zoom * factor));
    redraw();
  }
  canvas.onwheel = (e) => {
    e.preventDefault();
    magnify(e.deltaY > 0 ? 0.9 : 1.1);
  };
  for (const [id, Y, P] of [
    ["iso", 0.57, 0.68],
    ["top", 0, Math.PI / 2],
    ["front", 0, 0],
    ["side", Math.PI / 2, 0],
  ])
    document.getElementById(id).onclick = () => {
      yaw = id === "iso" && scene[0]?.vehicle ? -0.77 : Y;
      pitch = id === "iso" && scene[0]?.vehicle ? 0.27 : P;
      zoom = 1;
      redraw();
    };
  document.getElementById("plus").onclick = () => magnify(1.25);
  document.getElementById("minus").onclick = () => magnify(0.8);
  document.getElementById("wire").onclick = (e) => {
    lines = !lines;
    e.target.classList.toggle("active", lines);
    redraw();
  };
  return (objects) => {
    if (!!scene[0]?.vehicle !== !!objects[0]?.vehicle) {
      yaw = objects[0]?.vehicle ? -0.77 : 0.57;
      pitch = objects[0]?.vehicle ? 0.27 : 0.68;
      zoom = 1;
    }
    scene = objects;
    redraw();
  };
}
