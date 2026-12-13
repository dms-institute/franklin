// A small nearest-centroid text classifier for offline part-family suggestions.
const vocabulary = {
  Organizer:
    "organizer organise organize drawer divider compartments separator desk cutlery divided tray storage console",
  "Round bin":
    "round bin cup holder cylindrical pot pencil jar circular container",
  "Ventilated tray":
    "ventilated tray drain draining soap dish slotted basket vents drainage",
  "Cable comb": "cable comb wires wire cord management tidy cable guide clips",
  Bezel: "bezel frame trim surround display border screen window",
  Knob: "knob dial handle rotary grip",
  Tray: "tray box open container catchall bin rectangular storage dish",
  Plate: "plate flat panel nameplate base sheet rectangle spacer pad",
  Ring: "ring washer donut annular circle collar gasket",
  Sleeve: "sleeve hollow tube rectangular through channel",
  Disc: "disc disk coaster puck solid round circle circular pad",
  Cover: "cover cap lid plug enclosure housing case",
};
function tokens(text) {
  const words = text.toLowerCase().match(/[a-z]+/g) || [];
  return words.flatMap((word) => [
    word,
    word,
    word,
    ...Array.from({ length: word.length - 2 }, (_, i) => word.slice(i, i + 3)),
  ]);
}
export function classify(text) {
  const input = new Set(tokens(text));
  const ranked = Object.entries(vocabulary)
    .map(([name, words]) => {
      const samples = tokens(words);
      const score =
        samples.filter((t) => input.has(t)).length / Math.sqrt(samples.length);
      return { name, score };
    })
    .sort((a, b) => b.score - a.score);
  if (!ranked.length || ranked[0].score < 0.5)
    throw Error("Describe a supported part family or use the language model.");
  return ranked[0].name;
}
export function brief(text, defaults) {
  const prompt = text.toLowerCase();
  const name =
    Object.keys(defaults).find((k) =>
      new RegExp("\\b" + k.toLowerCase() + "\\b").test(prompt),
    ) || classify(prompt);
  const sizes = [...defaults[name]],
    assumed = new Set(["width", "depth", "height", "wall"]);
  const unit = (u) => ({ cm: 10, in: 25.4, inch: 25.4, inches: 25.4 })[u] || 1;
  const dims = prompt.match(
    /([\d.]+)\s*(?:x|×|by)\s*([\d.]+)\s*(?:x|×|by)\s*([\d.]+)\s*(mm|cm|inches|inch|in\b)?/,
  );
  if (dims)
    for (let i = 0; i < 3; i++) {
      sizes[i] = Number(dims[i + 1]) * unit(dims[4]);
      assumed.delete(["width", "depth", "height"][i]);
    }
  for (const [, v, u, axis] of prompt.matchAll(
    /([\d.]+)\s*(mm|cm|inches|inch|in)?\s*(wide|width|deep|depth|tall|high|height|wall|thick|diameter)/g,
  )) {
    const i = /wide|width|diameter/.test(axis)
      ? 0
      : /deep|depth/.test(axis)
        ? 1
        : axis === "wall"
          ? 3
          : 2;
    sizes[i] = Number(v) * unit(u);
    assumed.delete(["width", "depth", "height", "wall"][i]);
    if (axis === "diameter") {
      sizes[1] = sizes[0];
      assumed.delete("depth");
    }
  }
  return { name, sizes, assumed: [...assumed] };
}
const printGuidance = `You are Franklin Print. For a repair or replica, lead the inspection.
Do not require the user to identify the object, name the failed part or diagnose it.
Use the brief, previous observations and any supplied frame. Never claim to see an absent image.
If evidence is missing, return only {"guidance":"next step","observations":"brief evidence and uncertainties"} instead of geometry.
Ask for one useful photo at a time. Explain what to include, camera angle, distance or framing, and why it matters.
Start wide if context is unclear. Adapt after each view. Request a close-up, side view, intact counterpart or mating surface only when useful.
For scale ask for a ruler in the same plane, shot straight on, or a direct measurement. Editor defaults are not measurements.
If a view is blurry or obstructed, explain how to retake it. Avoid unsafe handling and private identifiers.
If images cannot be shared, guide the user through an observable check or measurement.
Do not guess fit or propose functional safety-critical replacements. Explain limitations via guidance.
For new designs or sufficiently documented cosmetic parts, use the geometry format below.`;

export async function propose({
  print = false,
  history = [],
  model,
  prompt,
  image,
  provider,
  verify,
  signal,
}) {
  const instruction =
    "Return a single JSON object only. Design a cosmetic non-load-bearing item. Required kind: Tray, Plate, Ring, Sleeve, Cover or Disc. Required numeric w,d,h,t in mm for width, depth, height, wall. Optional features array of up to 12 objects, each with shape Box, Rounded box, Cylinder, Cone, Sphere or Hexagon, op Join, Cut or Intersect and all numeric fields w,d,h,x,y,z,rx,ry,rz. Offsets are from the base center at its bottom. Rotations are degrees. Use overlapping solids. No code. ";
  const system = print ? printGuidance + "\n" + instruction : instruction;
  let correction = "",
    session;
  try {
    if (provider === "browser") {
      if (image) throw Error("Use Ollama vision for a reference frame.");
      if (
        !globalThis.LanguageModel ||
        (await LanguageModel.availability()) !== "available"
      )
        throw Error(
          "No installed browser language model. Use local Ollama or Build from template.",
        );
      session = await LanguageModel.create({
        signal,
        ...(print ? { initialPrompts: [{ role: "system", content: system }] } : {}),
      });
    }
    for (let attempt = 0; attempt < 2; attempt++) {
      const text = print
        ? prompt + "\nFrame attached: " + Boolean(image) +
          "\nPrevious inspection notes: " + JSON.stringify(history) + correction
        : instruction + prompt + correction;
      let output;
      if (session) output = await session.prompt(text, { signal });
      else {
        const res = await fetch("http://localhost:11434/api/generate", {
          method: "POST",
          signal,
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            model,
            stream: false,
            format: "json",
            options: { seed: 42, temperature: 0, num_predict: 3000 },
            ...(print ? { system } : {}),
            prompt: text,
            ...(image ? { images: [image] } : {}),
          }),
        });
        if (!res.ok)
          throw Error(
            "Ollama refused the request. Check model and allowed origins.",
          );
        output = (await res.json()).response;
      }
      try {
        const p = JSON.parse(
          output.trim().replace(/^```(?:json)?\s*|\s*```$/g, ""),
        );
        if (print && typeof p.guidance === "string" && p.guidance.trim())
          return {
            guidance: p.guidance.trim(),
            observations: typeof p.observations === "string" ? p.observations : "",
          };
        if (
          p.blank ||
          (p.features &&
            (!Array.isArray(p.features) ||
              p.features.length > 12 ||
              p.features.some((f) => ["Sketch", "STL"].includes(f.shape))))
        )
          throw Error("Use up to 12 primitive features.");
        return verify(p);
      } catch (e) {
        if (attempt)
          throw Error("Model produced invalid geometry twice. " + e.message);
        correction =
          "\nPrevious result rejected: " +
          e.message.slice(0, 160) +
          ". Return corrected JSON.";
      }
    }
  } finally {
    session?.destroy();
  }
}
