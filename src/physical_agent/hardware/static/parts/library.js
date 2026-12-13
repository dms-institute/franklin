import { vehicleDimensions } from "./geometry.js?v=7";
export function parseLibrary(records) {
  if (!Array.isArray(records) || !records.length || records.length > 10000)
    throw Error("Import a JSON array with 1–10,000 vehicle records.");
  const seen = new Set();
  return records.map((row, i) => {
    const { identity, source, L, W, H, B } = row;
    if (
      typeof identity !== "string" ||
      !identity.trim() ||
      identity.length > 180 ||
      typeof source !== "string" ||
      !source.trim() ||
      source.length > 512 ||
      seen.has(identity.trim())
    )
      throw Error("Check unique identity and source on row " + (i + 1));
    const car = { identity: identity.trim(), source, L, W, H, B };
    for (const k of ["overhang", "diameter", "roofStart", "roofEnd"])
      if (row[k] != null) car[k] = row[k];
    vehicleDimensions(car);
    seen.add(car.identity);
    return car;
  });
}
// Keep licensed reference meshes in this browser, separate from downloadable projects.
export function storeMesh(key, value) {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open("franklin-vehicle-reference", 1);
    req.onupgradeneeded = () => req.result.createObjectStore("meshes");
    req.onerror = () => reject(req.error);
    req.onsuccess = () => {
      const db = req.result,
        tx = db.transaction(
          "meshes",
          value === undefined ? "readonly" : "readwrite",
        ),
        items = tx.objectStore("meshes");
      const task =
        value === undefined
          ? items.get(key)
          : value === null
            ? items.delete(key)
            : items.put(value, key);
      tx.oncomplete = () => {
        db.close();
        resolve(task.result);
      };
      tx.onabort = () => {
        db.close();
        reject(tx.error);
      };
    };
  });
}
export function referenceMesh(buffer) {
  const view = new DataView(buffer),
    points = [];
  if (
    buffer.byteLength >= 84 &&
    view.getUint32(80, true) * 50 + 84 === buffer.byteLength
  ) {
    for (let i = 96; i < buffer.byteLength; i += 50)
      for (let j = 0; j < 36; j += 12)
        points.push([0, 4, 8].map((k) => view.getFloat32(i + j + k, true)));
  } else {
    const text = new TextDecoder().decode(buffer);
    for (const match of text.matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/gi))
      points.push(match.slice(1).map(Number));
  }
  if (!points.length || points.length % 3 || points.length > 600000)
    throw Error("Use a vehicle STL with 1–200,000 triangles.");
  const low = [Infinity, Infinity, Infinity],
    high = low.map(() => -Infinity);
  for (const p of points)
    for (let i = 0; i < 3; i++) {
      low[i] = Math.min(low[i], p[i]);
      high[i] = Math.max(high[i], p[i]);
    }
  const size = high.map((v, i) => v - low[i]);
  if (!size.every((n) => Number.isFinite(n) && n > 0))
    throw Error("Invalid vehicle extents.");
  return {
    size,
    points: points.map((p) => p.map((x, i) => (x - low[i]) / size[i])),
  };
}
export function scaledMesh({ points, size }, { L, W, H }) {
  const dimensions = [L, W, H],
    ratios = dimensions.map((x, i) => x / size[i]);
  if (Math.max(...ratios) > 1.08 * Math.min(...ratios))
    throw Error(
      "STL proportions differ by over 8%. Check vehicle, axes and dimensions.",
    );
  return {
    vertices: points.map((p) => p.map((x, i) => x * dimensions[i])),
    faces: Array.from({ length: points.length / 3 }, (_, i) => [
      3 * i,
      3 * i + 1,
      3 * i + 2,
    ]),
  };
}
