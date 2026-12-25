// SPDX-License-Identifier: Apache-2.0
// A multirotor as data for Franklin Light: meters, z up, feet at 0, front toward -x. `drone(count, diameter)` makes one with
// that many rotors of that size, for example from a solver scenario, and the result is plain JSON like any other object.
(() => {
  const light = globalThis.FranklinLight;
  light.drone = (count = 4, diameter = .1016) => {
    // Lengths below are for a 101.6 mm rotor and scale with it.
    const u = diameter / .1016, r = diameter / 2, turn = Math.PI * 2 / count, reach = count === 1 ? 0 : Math.max(.9 * diameter, 1.18 * diameter / (2 * Math.sin(turn / 2)));
    const plane = .06 * u, parts = [], grow = (value) => (Array.isArray(value) ? value.map(grow) : value * u), wide = Math.max(1, Math.min(2.4, reach / (.0914 * u) * .8 + .2));
    const add = (mat, part) => parts.push({ mat, ...part });
    // Sizes in the body also grow with the number of arms, but only across.
    const across = (points) => points.map(([x, y]) => [x * u * wide, y * u * wide]), body = [[-.046, -.014], [-.032, -.027], [.034, -.027], [.047, -.016], [.047, .016], [.034, .027], [-.032, .027], [-.046, .014]];
    const box = (mat, low, high, cut = 0, more) => add(mat, { box: [low, high].map(([x, y, z]) => [x * u * wide, y * u * wide, z * u]), cut: cut * u, ...more });
    add("pan", { prism: across(body), z: grow([.018, .0215]), cut: .0008 * u });
    add("shell", { wall: across(body), z: grow([.0215, .031]), thick: .0016 * u });
    add("white", { wall: across(body.map(([x, y]) => [x * 1.006, y * 1.008])), z: grow([.0308, .0318]), thick: .0018 * u });
    add("panel", { prism: across(body), z: grow([.032, .0425]), cut: .0012 * u, taper: .0075 * u, cover: true });
    add("shell", { prism: across([[-.022, -.011], [-.016, -.0145], [.022, -.0145], [.028, -.011], [.028, .011], [.022, .0145], [-.016, .0145], [-.022, .011]]), z: grow([.0425, .047]), cut: .001 * u, taper: .002 * u, cover: true });
    box("led", [-.012, -.0006, .0466], [.016, .0006, .0473], 0, { cover: true });
    for (let i = 0; i < 6; i++) for (const y of [-.0115, .0095]) box("pan", [.002 + i * .003, y, .0466], [.0034 + i * .003, y + .002, .0474], 0, { cover: true });
    // Inside: battery, flight controller, and power stage.
    box("cell", [.004, -.0125, .022], [.041, .0125, .0305], .001); box("white", [.012, -.0127, .0222], [.0145, .0127, .0307]); box("blue", [.031, -.0127, .0222], [.0325, .0127, .0307]);
    box("board", [-.03, -.016, .0225], [0, .016, .0237]); for (const x of [-.0265, -.0065]) for (const y of [-.0125, .0125]) add("steel", { loft: grow([[.0215, .0011], [.0275, .0011]]), at: [x * u * wide, y * u * wide, 0] });
    box("board", [-.03, -.016, .0266], [0, .016, .0276]); box("chip", [-.02, -.005, .0276], [-.01, .005, .0288], .0003); box("chip", [-.0265, .0065, .0276], [-.0205, .0115, .0284]); box("steel", [-.0085, -.0115, .0276], [-.0035, -.0055, .0294], .0003);
    for (let i = 0; i < 4; i++) box("chip", [-.0265 + i * .006, -.0145, .0276], [-.0225 + i * .006, -.0105, .0283]);
    for (const [y, mat] of [[-.004, "blue"], [.004, "white"]]) add(mat, { rod: [[.004, y, .029], [.0005, y * 1.2, .0325], [-.004, y * 1.7, .0285]].map(([x, b, z]) => [x * u * wide, b * u * wide, z * u]), r: .0008 * u });
    // Camera, sensors, and antennas.
    box("shell", [-.054, -.0095, .0205], [-.043, .0095, .0335], .0018); add("steel", { loft: grow([[0, .0062], [.0022, .0062], [.003, .0054]]), at: [-.0535 * u * wide, 0, .027 * u], tip: -Math.PI / 2 });
    add("glass", { ball: [[0, 0, 0], grow([.002, .005, .005])], at: [-.0535 * u * wide - .003 * u, 0, .027 * u] });
    for (const y of [-.0205, .0205]) box("led", [-.0405, y - .0013, .0255], [-.0375, y + .0013, .0272]);
    for (const y of [-1, 1]) add("pan", { rod: [[.044, y * .012, .03], [.056, y * .017, .047]].map(([x, b, z]) => [x * u * wide, b * u * wide, z * u]), r: .001 * u });
    for (let i = 0; i < count; i++) {
      const angle = turn * (i + .5), [x, y] = [Math.cos(angle) * reach, Math.sin(angle) * reach], at = (z) => [x, y, z * u], front = Math.cos(angle) < -.1;
      if (count > 1) {
        const from = .024 * u * wide;
        add("shell", { prism: [[from, -.0085 * u], [reach, -.0052 * u], [reach, .0052 * u], [from, .0085 * u]], z: grow([.0215, .029]), cut: .0014 * u, turn: angle });
        add("white", { box: [[from + (reach - from) * .5, -.0008 * u, .0288 * u], [reach - .014 * u, .0008 * u, .0294 * u]], turn: angle });
      }
      add("shell", { prism: Array.from({ length: 8 }, (_, k) => { const a = (k + .5) * Math.PI / 4; return [Math.cos(a) * .0122 * u, Math.sin(a) * .0122 * u]; }), z: grow([.0185, .031]), cut: .0016 * u, at: [x, y, 0], turn: angle });
      add("pan", { prism: grow([[-.0045, -.003], [.0045, -.003], [.0045, .003], [-.0045, .003]]), z: grow([.002, .0195]), cut: .0008 * u, at: [x, y, 0], turn: angle }); add("rubber", { box: [grow([-.0062, -.0045, 0]), grow([.0062, .0045, .003])], cut: .001 * u, at: [x, y, 0], turn: angle });
      // Motor: base, windings, bell, and shaft.
      add("dark", { loft: grow([[.031, .0085], [.0325, .0085]]), at: [x, y, 0] }); add("copper", { loft: grow([[.0325, .0066], [.0385, .0066]]), at: [x, y, 0] });
      for (let k = 0; k < 9; k++) add("pan", { box: [grow([.0052, -.0006, .0325]), grow([.0074, .0006, .0385])], at: [x, y, 0], turn: angle + k * Math.PI * 2 / 9 });
      add("steel", { loft: grow([[.0385, .0092], [.0395, .0096], [.047, .0096], [.0495, .0078]]), at: [x, y, 0] }); add("blue", { loft: grow([[.0425, .00975], [.0441, .00975]]), at: [x, y, 0] });
      add("steel", { loft: grow([[.0495, .0014], [.0645, .0014]]), at: [x, y, 0] }); add("pan", { loft: [[plane - .0035 * u, .0052 * u], [plane + .0022 * u, .0052 * u], [plane + .0034 * u, .004 * u]], at: [x, y, 0] }); add("white", { loft: grow([[.0633, .0024], [.0652, .0019]]), at: [x, y, 0] });
      // Neighbors turn opposite ways, so their blades mirror each other.
      const way = i % 2 ? -1 : 1, start = angle + .5 + i * 1.1;
      for (const half of [0, Math.PI]) for (const [a, b, ca, cb, pitch, mat] of [[.07, .3, .1, .2, .3, "blade"], [.3, .62, .2, .165, .22, "blade"], [.62, .9, .165, .1, .16, "blade"], [.9, 1, .1, .05, .13, front ? "white" : "blade"]]) {
        const side = [[-.4 * ca, a], [.6 * ca, a], [.6 * cb, b], [-.4 * cb, b]].map(([p, q]) => [p * r, q * r]), outline = way > 0 ? side : side.map(([p, q]) => [-p, q]).reverse();
        add(mat, { prism: outline, z: [-.009 * r, .009 * r], cut: .004 * r, at: at(.06), turn: start + half, tip: way * pitch });
      }
    }
    return { name: "Multirotor", size: [2 * (reach + r), 2 * (reach + r), .066 * u], rotors: { count, diameter, reach, plane }, materials: {
      shell: { color: "#17191d", rough: .42, kind: 12 }, panel: { color: "#2b2f36", rough: .38, kind: 12 }, pan: { color: "#0e1013", rough: .5, kind: 12 }, blade: { color: "#14161a", rough: .3 }, rubber: { color: "#0b0c0e", rough: .82 },
      steel: { color: "#c9ced6", rough: .24, metal: 1 }, dark: { color: "#5a616b", rough: .3, metal: 1 }, copper: { color: "#d08a5a", rough: .3, metal: 1 }, white: { color: "#eef1f4", rough: .45 }, blue: { color: "#1f6dff", rough: .3 }, led: { color: "#3f8cff", glow: 5 },
      cell: { color: "#22262d", rough: .45 }, board: { color: "#101a26", rough: .4 }, chip: { color: "#08090b", rough: .35 }, glass: { color: "#05070a", rough: .06 } }, parts };
  };
  light.define("drone", light.drone());
})();
