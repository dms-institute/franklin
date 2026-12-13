// Orthographic visual hull for centered, constant-speed turntable captures.
export function silhouette(data, w, h, threshold) {
  const rgb = [0, 1, 2].map((c) => {
    const samples = [];
    for (let x = 0; x < w; x++)
      for (const y of [0, h - 1]) samples.push(data[4 * (y * w + x) + c]);
    return samples.sort((a, b) => a - b)[w];
  });
  const mask = new Uint8Array(w * h);
  for (let i = 0; i < mask.length; i++) {
    const r = data[4 * i] - rgb[0],
      g = data[4 * i + 1] - rgb[1],
      b = data[4 * i + 2] - rgb[2];
    mask[i] = r * r + g * g + b * b > threshold * threshold * 3;
  }
  // Discard disconnected speckle, labels and the background.
  let best = [],
    queue = new Int32Array(w * h);
  for (let i = 0; i < mask.length; i++)
    if (mask[i]) {
      let end = 1;
      queue[0] = i;
      mask[i] = 0;
      for (let j = 0; j < end; j++) {
        const p = queue[j];
        for (const n of [p - w, p + w, p - 1, p + 1])
          if (mask[n] && Math.abs((n % w) - (p % w)) <= 1) {
            queue[end++] = n;
            mask[n] = 0;
          }
      }
      if (end > best.length) best = queue.slice(0, end);
    }
  if (best.length < 0.01 * w * h || best.length > 0.88 * w * h)
    throw Error(
      "Cannot isolate the object. Use a plain contrasting backdrop or adjust sensitivity.",
    );
  const rows = Array.from({ length: h }, () => [w, -1]);
  let top = h,
    bottom = 0;
  for (const p of best) {
    const y = Math.floor(p / w),
      x = p % w;
    if (!x || x === w - 1 || !y || y === h - 1)
      throw Error(
        "Object touches frame edge. Leave a visible border on all sides.",
      );
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
    rows[y][0] = Math.min(rows[y][0], x);
    rows[y][1] = Math.max(rows[y][1], x);
  }
  if (bottom - top < 12) throw Error("Object too small in frame.");
  return rows
    .slice(top, bottom + 1)
    .map(([a, b]) => [a - w / 2, b + 1 - w / 2]);
}
export function reconstruct(views, height) {
  if (
    !Number.isFinite(height) ||
    height < 0.1 ||
    height > 2000 ||
    views.length < 8
  )
    throw Error(
      "Enter the measured object height in mm and provide at least eight views.",
    );
  const heights = views.map((v) => v.length);
  if (Math.max(...heights) > 1.13 * Math.min(...heights))
    throw Error(
      "Object height varies across frames. Lock camera position and check contrast.",
    );
  const sides = 64,
    levels = Math.min(64, Math.min(...heights)),
    points = [],
    indices = [];
  for (let j = 0; j < levels; j++) {
    const planes = views.map((rows, k) => {
      const index = Math.round((1 - j / (levels - 1)) * (rows.length - 1));
      const local = rows.slice(Math.max(0, index - 1), index + 2);
      const a = Math.min(...local.map((r) => r[0])),
        b = Math.max(...local.map((r) => r[1]));
      if (a >= 0 || b <= 0)
        throw Error(
          "Center the rotation axis in frame. Each cross-section must include the axis.",
        );
      return [
        (a * height) / rows.length,
        (b * height) / rows.length,
        (k * 2 * Math.PI) / views.length,
      ];
    });
    for (let i = 0; i < sides; i++) {
      const angle = (i * 2 * Math.PI) / sides;
      let radius = Infinity;
      for (const [lo, hi, theta] of planes) {
        const c = Math.cos(angle - theta);
        if (Math.abs(c) > 1e-8)
          radius = Math.min(radius, (c > 0 ? hi : lo) / c);
      }
      points.push([
        radius * Math.cos(angle),
        radius * Math.sin(angle),
        (j * height) / (levels - 1),
      ]);
      const a = j * sides + i,
        b = j * sides + ((i + 1) % sides);
      if (j) indices.push([a - sides, b - sides, b], [a - sides, b, a]);
    }
  }
  const last = (levels - 1) * sides;
  for (let i = 1; i < sides - 1; i++)
    indices.push([0, i + 1, i], [last, last + i, last + i + 1]);
  return { vertices: points, faces: indices };
}
export async function scan(video, height, threshold, progress) {
  if (
    !Number.isFinite(video.duration) ||
    video.duration <= 0 ||
    !video.videoWidth
  )
    throw Error("Load a video of one complete rotation first.");
  const canvas = document.createElement("canvas"),
    ctx = canvas.getContext("2d", { willReadFrequently: true });
  const ratio = 420 / Math.max(video.videoWidth, video.videoHeight);
  const w = (canvas.width = Math.round(video.videoWidth * ratio)),
    h = (canvas.height = Math.round(video.videoHeight * ratio));
  const views = [],
    time = video.currentTime;
  video.pause();
  try {
    for (let i = 0; i < 24; i++) {
      progress(i + 1);
      await new Promise((resolve, reject) => {
        const timeout = setTimeout(() => done(false), 5000);
        function done(ok) {
          clearTimeout(timeout);
          video.onseeked = null;
          ok
            ? resolve()
            : reject(Error("Frame unavailable. Try a shorter MP4 or WebM."));
        }
        video.onseeked = () => done(true);
        video.currentTime = (video.duration * (i + 0.5)) / 24;
      });
      ctx.drawImage(video, 0, 0, w, h);
      views.push(
        silhouette(ctx.getImageData(0, 0, w, h).data, w, h, threshold),
      );
    }
    return reconstruct(views, height);
  } finally {
    video.currentTime = time;
  }
}
