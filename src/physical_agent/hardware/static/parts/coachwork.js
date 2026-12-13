import { vehicleDimensions } from "./geometry.js?v=7";
// Presentation shell only. Preserve measured extents and axle centers. The
// section shapes, fascia, glazing, wheels and trim are illustrative.
export function coachwork(car, paint, style) {
  const { L, W, H, B } = car,
    { front, r, start, end } = vehicleDimensions(car);
  const scene = [],
    glass = [37, 61, 83],
    rubber = [30, 35, 43],
    chrome = [181, 194, 203],
    dark = [52, 62, 76];
  function add(vertices, faces, color, finish = null) {
    scene.push({ vertices, faces, color, finish });
  }
  function loft(rings, color, finish) {
    const n = rings[0].length,
      faces = [],
      last = (rings.length - 1) * n;
    for (let a = 0; a < last; a++) {
      const b = a % n === n - 1 ? a - n + 1 : a + 1;
      faces.push([a, b, b + n], [a, b + n, a + n]);
    }
    for (let i = 1; i < n - 1; i++)
      faces.push([0, i + 1, i], [last, last + i, last + i + 1]);
    add(rings.flat(), faces, color, finish);
  }
  function box(x, y, z, dx, dy, dz, color, angle = 0) {
    const c = Math.cos(angle),
      s = Math.sin(angle);
    loft(
      [-1, 1].map((k) =>
        [
          [-1, -1],
          [1, -1],
          [1, 1],
          [-1, 1],
        ].map(([a, b]) => {
          const u = (k * dx) / 2,
            v = (b * dz) / 2;
          return [x + u * c - v * s, y + (a * dy) / 2, z + u * s + v * c];
        }),
      ),
      color,
    );
  }
  const suv = style === "Crossover",
    sedan = style === "Saloon";
  const belt = H * (suv ? 0.625 : 0.59),
    bottom = Math.min(r * 0.57, H * 0.15);
  const stations = [
    [0, 0.82, 0.85],
    [0.014, 0.87, 0.89],
    [0.043, 0.954, 0.94],
    [0.1, 0.986, 0.97],
    [0.2, 1, 0.99],
    [0.42, 0.985, 1],
    [0.65, 0.983, 1],
    [0.8, 1, 1.02],
    [0.93, 0.986, 1.015],
    [0.987, 0.926, 0.985],
    [1, 0.78, 0.94],
  ];
  const rings = stations.map(([x, f, g]) => {
    const w = (W * f) / 2,
      z = g * belt;
    return [
      [-0.86, bottom],
      [0.86, bottom],
      [0.96, bottom + H * 0.055],
      [1, z * 0.76],
      [0.992, z * 0.89],
      [0.956, z * 0.96],
      [0.86, z * 0.99],
      [0.55, z],
      [0, z * 1.014],
      [-0.55, z],
      [-0.86, z * 0.99],
      [-0.956, z * 0.96],
      [-0.992, z * 0.89],
      [-1, z * 0.76],
      [-0.96, bottom + H * 0.055],
    ].map(([y, h]) => [x * L, W / 2 + y * w, h]);
  });
  loft(rings, paint, "paint");
  const nose = start * 0.56,
    tail = end + (L - end) * (sedan ? 0.59 : 0.91);
  const cabin = [
    [nose, belt * 0.99, 0.91],
    [start * 0.86, H * 0.84, 0.86],
    [start, H * 0.962, 0.8],
    [start + 0.08 * (end - start), H * 0.988, 0.79],
    [start + 0.46 * (end - start), H, 0.785],
    [end - 0.06 * (end - start), H * 0.982, 0.8],
    [end, H * 0.954, 0.81],
    [end + 0.55 * (tail - end), H * 0.81, 0.86],
    [tail, belt * 0.99, 0.92],
  ];
  loft(
    cabin.map(([x, z, f]) =>
      [
        [-0.92, belt * 0.91],
        [0.92, belt * 0.91],
        [f, z * 0.965],
        [f * 0.86, z * 0.989],
        [0, z],
        [-f * 0.86, z * 0.989],
        [-f, z * 0.965],
      ].map(([y, h]) => [x, ((1 + y) * W) / 2, h]),
    ),
    glass,
    "glass",
  );
  const roof = cabin.slice(2, 7);
  loft(
    roof.map(([x, z, f]) =>
      [
        [-f * 0.99, z * 0.95],
        [f * 0.99, z * 0.95],
        [f, z * 0.97],
        [f * 0.86, z * 0.993],
        [0, z + 1],
        [-f * 0.86, z * 0.993],
        [-f, z * 0.97],
      ].map(([y, h]) => [x, ((1 + y) * W) / 2, h]),
    ),
    paint,
    "paint",
  );
  for (const side of [-1, 1]) {
    const edge = (f) => (W * (1 + side * f)) / 2;
    for (const [x1, x2, f1, f2, width, col] of [
      [nose + 0.012 * L, start, 0.923, 0.8, L * 0.023, paint],
      [
        start + 0.43 * (end - start),
        start + 0.43 * (end - start),
        0.933,
        0.797,
        L * 0.024,
        rubber,
      ],
      [tail - 0.018 * L, end, 0.922, 0.802, L * 0.028, paint],
    ]) {
      const bar = (x, f, z) =>
        [
          [-1, -1],
          [1, -1],
          [1, 1],
          [-1, 1],
        ].map(([u, v]) => [x + (u * width) / 2, edge(f) + v * W * 0.012, z]);
      loft([bar(x1, f1, belt * 0.957), bar(x2, f2, H * 0.953)], col);
    }
    box(
      (nose + tail) / 2,
      edge(0.934),
      belt * 0.97,
      tail - nose,
      W * 0.013,
      H * 0.022,
      chrome,
    );
    box(
      L * 0.51,
      edge(0.961),
      bottom + H * 0.05,
      L * 0.53,
      W * 0.025,
      H * 0.055,
      dark,
    );
    for (const fraction of [0.47, 0.71]) {
      box(
        L * fraction,
        edge(0.982),
        belt * 0.86,
        L * 0.045,
        W * 0.019,
        H * 0.018,
        chrome,
      );
      box(
        L * (fraction + 0.036),
        edge(0.985),
        belt * 0.64,
        L * 0.0024,
        W * 0.008,
        belt * 0.57,
        dark,
      );
    }
    box(
      L * 0.32,
      edge(0.974),
      belt * 1.11,
      L * 0.043,
      W * 0.052,
      H * 0.057,
      paint,
    );
    box(
      0.985 * L,
      edge(0.68),
      belt * 0.845,
      L * 0.03,
      W * 0.18,
      H * 0.066,
      [214, 43, 39],
    );
    for (const x of [front, front + B]) {
      function wheel(profile, col) {
        const loops = profile.map(([rad, f]) =>
          Array.from({ length: 56 }, (_, j) => {
            const a = (j * 2 * Math.PI) / 56;
            return [
              x + rad * r * Math.cos(a),
              edge(f),
              r + rad * r * Math.sin(a),
            ];
          }),
        );
        if (side > 0) loops.reverse();
        loft(loops, col);
      }
      wheel(
        [
          [0.96, 0.8],
          [1, 0.93],
          [1, 0.984],
          [0.956, 1.01],
          [0.855, 1.018],
        ],
        rubber,
      );
      wheel(
        [
          [0.7, 1.015],
          [0.7, 1.021],
        ],
        chrome,
      );
      wheel(
        [
          [0.63, 1.021],
          [0.63, 1.023],
        ],
        dark,
      );
      for (let i = 0; i < 10; i++) {
        const a = (i * Math.PI) / 5;
        box(
          x + 0.36 * r * Math.cos(a),
          edge(1.028),
          r + 0.36 * r * Math.sin(a),
          r * 0.57,
          W * 0.008,
          r * 0.079,
          chrome,
          a + 0.14,
        );
      }
      wheel(
        [
          [0.17, 1.025],
          [0.145, 1.043],
        ],
        chrome,
      );
      wheel(
        [
          [0.1, 1.043],
          [0.1, 1.045],
        ],
        dark,
      );
    }
  }
  box(L * 0.005, W / 2, H * 0.285, L * 0.011, W * 0.57, H * 0.146, rubber);
  for (let i = -2; i <= 2; i++)
    box(
      0,
      W / 2,
      H * (0.286 + i * 0.026),
      L * 0.003,
      W * 0.526,
      H * 0.006,
      dark,
    );
  box(L * 0.004, W / 2, H * 0.194, L * 0.014, W * 0.79, H * 0.03, dark);
  box(L * 0.998, W / 2, H * 0.32, L * 0.008, W * 0.32, H * 0.102, dark);
  // Split lenses and lower intakes. Keep these details separate from fit geometry.
  for (const side of [-1, 1]) {
    const y = W * (0.5 + side * 0.3);
    function lens(y, z, width, height, color, shift = 0) {
      const first = scene.length;
      box(0, y, z, 0.016 * L, width, height, color);
      for (const p of scene[first].vertices) {
        const relative = (side * (p[1] - W / 2)) / W;
        p[0] += L * (0.005 + shift + Math.max(0, relative - 0.31) * 0.12);
        p[2] += H * (relative - 0.3) * 0.17;
      }
    }
    lens(y, 0.45 * H, 0.225 * W, 0.069 * H, dark);
    lens(y, 0.469 * H, 0.212 * W, 0.011 * H, [242, 250, 255], -0.001);
    for (const off of [-0.049, 0.035])
      lens(
        y + side * W * off,
        0.44 * H,
        0.071 * W,
        0.026 * H,
        [190, 213, 237],
        -0.001,
      );
    lens(y + side * 0.054 * W, 0.278 * H, 0.085 * W, 0.074 * H, rubber);
    lens(y + side * 0.054 * W, 0.282 * H, 0.073 * W, 0.009 * H, chrome, -0.001);
    for (const x of [front, front + B]) {
      const arch = Array.from({ length: 33 }, (_, i) => {
        const a = ((i / 32) * 1.12 - 0.06) * Math.PI;
        return [
          [1.01, 0.986],
          [1.01, 1.013],
          [1.09, 1.013],
          [1.09, 0.986],
        ].map(([rad, f]) => [
          x + rad * r * Math.cos(a),
          W / 2 + (side * f * W) / 2,
          r + rad * r * Math.sin(a),
        ]);
      });
      if (side > 0) arch.reverse();
      loft(arch, suv ? rubber : paint);
    }
    if (suv)
      box(
        (start + end) / 2,
        W * (0.5 + side * 0.31),
        H * 0.995,
        end - start,
        W * 0.025,
        H * 0.028,
        dark,
      );
  }
  box(-0.003 * L, W * 0.5, H * 0.405, L * 0.009, W * 0.184, H * 0.025, dark);
  box(-0.006 * L, W * 0.5, H * 0.404, L * 0.006, W * 0.076, H * 0.018, chrome);
  return scene;
}
