import { zipSync } from "./zip.js";
export const kinds = ["Tray", "Plate", "Sleeve", "Ring", "Disc", "Cover"];
export function validate({ kind, w, d, h, t }) {
  if (
    !kinds.includes(kind) ||
    ![w, d, h, t].every((n) => Number.isFinite(n) && n >= 0.1 && n <= 2000)
  )
    throw Error("Use dimensions between 0.1 and 2000 mm.");
  if (
    !["Disc", "Plate"].includes(kind) &&
    (2 * t >= Math.min(w, d) || (["Tray", "Cover"].includes(kind) && t >= h))
  )
    throw Error("Reduce wall thickness to leave room inside.");
}
// Connect successive horizontal loops along a cross-section, outside first.
export function mesh(part) {
  validate(part);
  const { kind, w, d, h, t } = part,
    round = ["Disc", "Ring"].includes(kind),
    n = round ? 64 : 4;
  const vertices = [],
    faces = [];
  function loop(inset, z) {
    const start = vertices.length,
      a = w / 2 - inset,
      b = d / 2 - inset;
    for (let i = 0; i < n; i++) {
      const angle = (2 * Math.PI * i) / n;
      vertices.push([
        w / 2 + a * (round ? Math.cos(angle) : [-1, 1, 1, -1][i]),
        d / 2 + b * (round ? Math.sin(angle) : [-1, -1, 1, 1][i]),
        z,
      ]);
    }
    return start;
  }
  function bridge(a, b) {
    for (let i = 0; i < n; i++) {
      let j = (i + 1) % n;
      faces.push([a + i, a + j, b + j], [a + i, b + j, b + i]);
    }
  }
  function cap(a, up) {
    for (let i = 1; i < n - 1; i++)
      faces.push(up ? [a, a + i, a + i + 1] : [a, a + i + 1, a + i]);
  }
  const base = loop(0, 0),
    top = loop(0, h);
  bridge(base, top);
  if (["Plate", "Disc"].includes(kind)) {
    cap(base, false);
    cap(top, true);
  } else {
    const closed = ["Tray", "Cover"].includes(kind),
      rim = loop(t, h),
      bottom = loop(t, closed ? t : 0);
    bridge(top, rim);
    bridge(rim, bottom);
    if (closed) {
      cap(bottom, true);
      cap(base, false);
    } else bridge(bottom, base);
  }
  return { vertices, faces };
}
export function pack(parts, [width, depth, height], gap = 4) {
  if (
    ![width, depth, height].every(
      (v) => Number.isFinite(v) && v >= 1 && v <= 3000,
    ) ||
    !Number.isFinite(gap) ||
    gap < 0 ||
    gap > 100
  )
    throw Error("Check bed dimensions and spacing.");
  if (!parts.length || parts.length > 100) throw Error("Use 1–100 parts.");
  const plates = [];
  for (const part of [...parts].sort((a, b) => b.w * b.d - a.w * a.d)) {
    validate(part);
    let placed = false;
    for (let i = 0; i <= plates.length && !placed; i++) {
      const plate = plates[i] || [];
      const xs = [0, ...plate.map((p) => p.x + p.w + gap)],
        ys = [0, ...plate.map((p) => p.y + p.d + gap)];
      search: for (const y of [...new Set(ys)].sort((a, b) => a - b))
        for (const x of xs)
          for (const rotate of [false, true]) {
            const [w, d] = rotate ? [part.d, part.w] : [part.w, part.d];
            if (x + w > width || y + d > depth || part.h > height) continue;
            if (
              plate.some(
                (p) =>
                  x < p.x + p.w + gap &&
                  p.x < x + w + gap &&
                  y < p.y + p.d + gap &&
                  p.y < y + d + gap,
              )
            )
              continue;
            plate.push({ x, y, w, d, part, rotate });
            plates[i] = plate;
            placed = true;
            break search;
          }
      if (!placed && !plate.length)
        throw Error(part.kind + " exceeds this build volume.");
    }
  }
  return plates;
}
export function placed({ part, x, y, rotate }) {
  const { vertices, faces } = mesh(part);
  return {
    faces,
    vertices: vertices.map(([a, b, c]) =>
      rotate ? [x + part.d - b, y + a, c] : [x + a, y + b, c],
    ),
  };
}
export function stl(meshes) {
  let result = "solid Franklin\n";
  for (const { vertices, faces } of meshes)
    for (const face of faces) {
      const [a, b, c] = face.map((i) => vertices[i]),
        u = b.map((v, i) => v - a[i]),
        v = c.map((e, i) => e - a[i]);
      const normal = u.map(
        (_, i) =>
          u[(i + 1) % 3] * v[(i + 2) % 3] - u[(i + 2) % 3] * v[(i + 1) % 3],
      );
      result +=
        "facet normal " +
        normal.map((k) => k / Math.hypot(...normal)).join(" ") +
        "\nouter loop\n";
      for (const point of [a, b, c])
        result += "vertex " + point.join(" ") + "\n";
      result += "endloop\nendfacet\n";
    }
  return result + "endsolid Franklin\n";
}
export function threeMF(meshes) {
  const xml = (s) =>
    new TextEncoder().encode('<?xml version="1.0" encoding="UTF-8"?>' + s);
  let resources = "",
    build = "";
  meshes.forEach(({ vertices, faces }, i) => {
    resources +=
      '<object id="' +
      (i + 1) +
      '" type="model"><mesh><vertices>' +
      vertices
        .map(([x, y, z]) => `<vertex x="${x}" y="${y}" z="${z}"/>`)
        .join("") +
      "</vertices><triangles>" +
      faces
        .map(([a, b, c]) => `<triangle v1="${a}" v2="${b}" v3="${c}"/>`)
        .join("") +
      "</triangles></mesh></object>";
    build += '<item objectid="' + (i + 1) + '"/>';
  });
  return zipSync(
    {
      "[Content_Types].xml": xml(
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
      ),
      "_rels/.rels": xml(
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
      ),
      "3D/3dmodel.model": xml(
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>' +
          resources +
          "</resources><build>" +
          build +
          "</build></model>",
      ),
    },
    { mtime: new Date(2000, 0, 1) },
  );
}

// Approximate the body with transverse sections. Only overall dimensions and
// axle separation come from the reference, never infer local panel geometry.
export function vehicleDimensions({
  L,
  W,
  H,
  B,
  overhang,
  diameter,
  roofStart,
  roofEnd,
}) {
  if (
    ![L, W, H, B].every((v) => Number.isFinite(v) && v > 0 && v <= 30000) ||
    B >= L
  )
    throw Error("Invalid vehicle envelope.");
  const front = overhang ?? (L - B) / 2,
    r =
      diameter == null
        ? Math.min(0.21 * H, front * 0.85, (L - front - B) * 0.85, B / 5)
        : diameter / 2;
  const start = roofStart ?? 0.37 * L,
    end = roofEnd ?? 0.81 * L;
  if (
    ![front, r, start, end].every((v) => Number.isFinite(v) && v > 0) ||
    r > Math.min(front, L - front - B, B / 2, 0.42 * H) ||
    start >= end ||
    end >= L
  )
    throw Error("Check axle, tire and roof dimensions.");
  return { front, r, start, end };
}
export function vehicleModel(car) {
  const { L, W, H, B } = car,
    { front, r, start, end } = vehicleDimensions(car);
  const vertices = [],
    faces = [];
  for (const [x, width, height] of [
    [0, 0.88, 0.43],
    [(start / L) * 0.51, 0.99, 0.52],
    [start / L, 1, 1],
    [end / L, 1, 1],
    [1, 0.9, 0.6],
  ]) {
    const half = (W * width) / 2,
      i = vertices.length;
    for (const [y, z] of [
      [-half, r],
      [half, r],
      [half * 0.86, H * height],
      [-half * 0.86, H * height],
    ])
      vertices.push([L * x, W / 2 + y, z]);
    if (i)
      for (let j = 0; j < 4; j++) {
        const a = i + j,
          b = i + ((j + 1) % 4);
        faces.push([a - 4, b - 4, b], [a - 4, b, a]);
      }
  }
  faces.push([0, 2, 1], [0, 3, 2], [16, 17, 18], [16, 18, 19]);
  const result = [{ vertices, faces }];
  for (const x of [front, front + B])
    for (const y of [0, W * 0.9]) {
      const wheel = mesh({ kind: "Disc", w: 100, d: 100, h: 10, t: 1 });
      wheel.vertices = wheel.vertices.map(([u, v, z]) => [
        x + ((u - 50) * r) / 50,
        y + (z * W) / 100,
        ((100 - v) * r) / 50,
      ]);
      result.push(wheel);
    }
  return result;
}
export function fit(kind, width, depth, height, wall, clearance) {
  if (
    ![width, depth, height, wall, clearance].every(Number.isFinite) ||
    Math.min(width, depth, height) <= 0 ||
    clearance < 0
  )
    throw Error("Enter the measured dimensions and a nonnegative clearance.");
  const offset = kind === "Cover" ? 2 * (wall + clearance) : -2 * clearance;
  const p = {
    kind,
    w: width + offset,
    d: depth + offset,
    h: height + (kind === "Cover" ? wall + clearance : 0),
    t: wall,
  };
  validate(p);
  return p;
}
