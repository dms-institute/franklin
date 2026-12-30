// One recipe, compiled for every use in the page.
//
// A recipe is the plain data written by physical_agent.hardware.implicit. This
// turns it into straight-line arithmetic that is valid both as GLSL (the
// graphics chip draws it) and as JavaScript (the page collides with it), so the
// shape you see and the shape you bump into cannot drift apart.
//
// Three versions of a shape are written:
//   exact  the value implicit.py gives, for collision and for checking
//   march  the same surface, scaled so a ray may always step by the value
//   fine   exact, with waves too small for a pixel faded out, for shading

const AXIS = { x: 0, y: 1, z: 2 };
const TAU = 2 * Math.PI;
const len = (...v) => Math.hypot(...v);

export function bounds(r) {
  const c = r.centre || [0, 0, 0];
  const around = h => [c.map((v, i) => v - h[i]), c.map((v, i) => v + h[i])];
  const pad = ([a, b], m) => [a.map(v => v - m), b.map(v => v + m)];
  const many = () => r.of.map(bounds);
  const join = bs => [0, 1, 2].map(i => Math.min(...bs.map(b => b[0][i])))
    .map((v, i, a) => i === 2 ? [a, [0, 1, 2].map(j => Math.max(...bs.map(b => b[1][j])))] : v)[2];
  const meet = bs => [[0, 1, 2].map(i => Math.max(...bs.map(b => b[0][i]))),
    [0, 1, 2].map(i => Math.min(...bs.map(b => b[1][i])))];
  switch (r.op) {
    case 'sphere': return around([r.radius_m, r.radius_m, r.radius_m]);
    case 'box': case 'rounded_box': return around(r.size_m.map(v => v / 2));
    case 'cylinder': return around([0, 1, 2].map(i => i === AXIS[r.axis || 'z'] ? r.height_m / 2 : r.radius_m));
    case 'capsule': return pad([r.start.map((v, i) => Math.min(v, r.end[i])),
      r.start.map((v, i) => Math.max(v, r.end[i]))], r.radius_m);
    case 'torus': return around([r.major_m + r.minor_m, r.major_m + r.minor_m, r.minor_m]);
    case 'plane': return around([1, 1, 1]);
    case 'loft': return bounds(loft(r));
    case 'union': return join(many());
    case 'smooth_union': return pad(join(many()), r.blend_m);
    case 'intersection': case 'smooth_intersection': return meet(many());
    case 'difference': case 'smooth_difference': return bounds(r.of[0]);
  }
  const b = bounds(r.of), [lo, hi] = b;
  switch (r.op) {
    case 'shell': return pad(b, r.wall_m);
    case 'offset': return pad(b, Math.max(r.distance_m, 0));
    case 'translate': return [lo.map((v, i) => v + r.delta[i]), hi.map((v, i) => v + r.delta[i])];
    case 'rotate': {
      // Turn the eight corners: tighter than the ball the Python version keeps.
      const m = turn(r.axis, r.angle_rad), out = [[1e9, 1e9, 1e9], [-1e9, -1e9, -1e9]];
      for (let k = 0; k < 8; k++) {
        const p = [0, 1, 2].map(i => (k >> i & 1 ? hi : lo)[i]);
        for (let i = 0; i < 3; i++) {
          const v = m[i][0] * p[0] + m[i][1] * p[1] + m[i][2] * p[2];
          out[0][i] = Math.min(out[0][i], v); out[1][i] = Math.max(out[1][i], v);
        }
      }
      return out;
    }
    case 'scale': return [lo.map((v, i) => v * r.factors[i]), hi.map((v, i) => v * r.factors[i])];
    case 'taper': {
      const w = Math.max(Math.abs(r.start), Math.abs(r.end)), a = AXIS[r.along];
      return [lo.map((v, i) => i === a ? v : v * w), hi.map((v, i) => i === a ? v : v * w)];
    }
    case 'mirror': {
      const a = AXIS[r.axis], m = Math.abs(hi[a]);
      return [lo.map((v, i) => i === a ? -m : v), hi.map((v, i) => i === a ? m : v)];
    }
    case 'repeat': {
      const reach = r.counts.map((n, i) => (n - 1) / 2 * r.spacing[i]);
      return [lo.map((v, i) => v - reach[i]), hi.map((v, i) => v + reach[i])];
    }
    case 'polar': {
      const m = len(Math.max(Math.abs(lo[0]), Math.abs(hi[0])), Math.max(Math.abs(lo[1]), Math.abs(hi[1])));
      return [[-m, -m, lo[2]], [m, m, hi[2]]];
    }
    case 'waves': return pad(b, r.terms.reduce((s, t) => s + Math.abs(t[0]), 0));
    case 'warp': {
      const m = [0, 1, 2].map(i => r.terms.reduce((s, t) => s + Math.abs(t[i]), 0));
      return [lo.map((v, i) => v - m[i]), hi.map((v, i) => v + m[i])];
    }
  }
  throw new Error('No bounds for the shape operation "' + r.op + '".');
}

function turn(axis, angle) {
  const c = Math.cos(angle), s = Math.sin(angle);
  return axis === 'x' ? [[1, 0, 0], [0, c, -s], [0, s, c]]
    : axis === 'y' ? [[c, 0, s], [0, 1, 0], [-s, 0, c]] : [[c, -s, 0], [s, c, 0], [0, 0, 1]];
}

function loft(r) {
  const of = r.spine.slice(1).map((end, i) => ({
    op: 'capsule', start: r.spine[i], end, radius_m: (r.radii_m[i] + r.radii_m[i + 1]) / 2 }));
  return of.length === 1 ? of[0] : { op: r.blend_m > 0 ? 'smooth_union' : 'union', of, blend_m: r.blend_m };
}

const num = v => {
  if (!Number.isFinite(v)) throw new Error('A shape recipe holds a number that is not finite.');
  const s = String(v);
  return v < 0 ? '(' + dot(s) + ')' : dot(s);
};
const dot = s => /[.e]/.test(s) ? s : s + '.0';

class Writer {
  constructor(mode, smallest, inputs) {
    Object.assign(this, { mode, smallest, inputs, lines: [], n: 0 });
  }
  // A dimension: written into the program, or, when `inputs` is a list, passed to
  // it, so shapes that differ only in size share one program.
  num(v) {
    if (!this.inputs) return num(v);
    if (!Number.isFinite(v)) num(v);
    const i = this.inputs.push(v) - 1;
    return `C[${i >> 2}].${'xyzw'[i & 3]}`;
  }
  let_(expr) { const v = 'v' + this.n++; this.lines.push(`F ${v}=${expr};`); return v; }
  point(x, y, z) { return [x, y, z].map(e => /^[a-z]\w*$/.test(e) ? e : this.let_(e)); }
  from(p, c) { return p.map((v, i) => c[i] ? this.let_(`${v}-${this.num(c[i])}`) : v); }
  len2(a, b) { return `sqrt(${a}*${a}+${b}*${b})`; }
  box(p, half) {
    const q = p.map((v, i) => this.let_(`abs(${v})-${this.num(half[i])}`));
    const o = q.map(v => this.let_(`max(${v},0.0)`));
    return this.let_(`sqrt(${o[0]}*${o[0]}+${o[1]}*${o[1]}+${o[2]}*${o[2]})+min(max(${q[0]},max(${q[1]},${q[2]})),0.0)`);
  }
  smin(a, b, k) {
    if (!(k > 0)) return this.let_(`min(${a},${b})`);
    const h = this.let_(`min(max(0.5+0.5*(${b}-${a})/${this.num(k)},0.0),1.0)`);
    return this.let_(`${b}*(1.0-${h})+${a}*${h}-${this.num(k)}*${h}*(1.0-${h})`);
  }
  neg(a) { return this.let_(`-${a}`); }
  phase(p, k, ph, rate) {
    const parts = [0, 1, 2].filter(i => k[i]).map(i => `${this.num(k[i])}*${p[i]}`);
    parts.push(this.num(ph));
    if (rate) parts.push(`${this.num(rate)}*tm`);
    return `sin(${parts.join('+')})`;
  }
  leaf(r, p) {
    const q = this.from(p, r.centre || [0, 0, 0]);
    switch (r.op) {
      case 'sphere': return this.let_(`sqrt(${q[0]}*${q[0]}+${q[1]}*${q[1]}+${q[2]}*${q[2]})-${this.num(r.radius_m)}`);
      case 'box': return this.box(q, r.size_m.map(v => v / 2));
      case 'rounded_box': return this.let_(`${this.box(q, r.size_m.map(v => v / 2 - r.radius_m))}-${this.num(r.radius_m)}`);
      case 'cylinder': {
        const a = AXIS[r.axis || 'z'], [i, j] = [0, 1, 2].filter(k => k !== a);
        const rad = this.let_(`${this.len2(q[i], q[j])}-${this.num(r.radius_m)}`);
        const ax = this.let_(`abs(${q[a]})-${this.num(r.height_m / 2)}`);
        const o = this.let_(`max(${rad},0.0)`), u = this.let_(`max(${ax},0.0)`);
        return this.let_(`${this.len2(o, u)}+min(max(${rad},${ax}),0.0)`);
      }
      case 'capsule': {
        const s = r.end.map((v, i) => v - r.start[i]), l = s.reduce((a, v) => a + v * v, 0) || 1;
        const g = this.from(p, r.start);
        const t = this.let_(`min(max((${g.map((v, i) => `${v}*${this.num(s[i])}`).join('+')})/${this.num(l)},0.0),1.0)`);
        const e = g.map((v, i) => s[i] ? this.let_(`${v}-${t}*${this.num(s[i])}`) : v);
        return this.let_(`sqrt(${e.map(v => `${v}*${v}`).join('+')})-${this.num(r.radius_m)}`);
      }
      case 'torus': {
        const rad = this.let_(`${this.len2(q[0], q[1])}-${this.num(r.major_m)}`);
        return this.let_(`${this.len2(rad, q[2])}-${this.num(r.minor_m)}`);
      }
      case 'plane': {
        const l = len(...r.normal) || 1;
        return this.let_(p.map((v, i) => `${v}*${this.num(r.normal[i] / l)}`).join('+') + `-${this.num(r.offset_m || 0)}`);
      }
    }
    return null;
  }

  // `edge` is true while only hard joins sit above this node. There, a value may
  // be scaled without moving the surface, which is what the march version needs.
  // Returns the variable and the steepest the value can be per metre.
  emit(r, p, edge) {
    const march = this.mode === 'march';
    const safe = (v, slope) => march && edge && slope > 1 ? [this.let_(`${v}*${this.num(1 / slope)}`), 1] : [v, slope];
    const leaf = this.leaf(r, p);
    if (leaf) return [leaf, 1];
    if (r.op === 'loft') return this.emit(loft(r), p, edge);
    if (Array.isArray(r.of)) {
      const smooth = r.op.startsWith('smooth_') && r.blend_m > 0, kind = r.op.replace('smooth_', '');
      const parts = r.of.map(q => this.emit(q, p, edge && !smooth));
      const slope = Math.max(...parts.map(q => q[1]));
      let a = parts[0][0];
      for (const [b] of parts.slice(1)) {
        if (kind === 'union') a = this.smin(a, b, smooth ? r.blend_m : 0);
        else if (smooth) a = this.neg(this.smin(this.neg(a), kind === 'difference' ? b : this.neg(b), r.blend_m));
        else a = this.let_(`max(${a},${kind === 'difference' ? '-' : ''}${b})`);
      }
      return safe(a, slope);
    }
    const near = (q, s = 1) => { const [v, l] = this.emit(r.of, q, edge); return safe(v, l * s); };
    switch (r.op) {
      case 'shell': case 'offset': {
        const [v, l] = this.emit(r.of, p, false);
        return safe(this.let_(r.op === 'shell' ? `abs(${v})-${this.num(r.wall_m / 2)}` : `${v}-${this.num(r.distance_m)}`), l);
      }
      case 'translate': return near(this.from(p, r.delta));
      case 'rotate': {
        const m = turn(r.axis, -r.angle_rad);
        return near(this.point(...m.map((row, i) => row[i] === 1 ? p[i]
          : row.map((v, j) => v ? `${this.num(v)}*${p[j]}` : '').filter(Boolean).join('+'))));
      }
      case 'scale': {
        const k = Math.min(...r.factors.map(Math.abs)) || 1;
        const [v, l] = this.emit(r.of, this.point(...p.map((v, i) => `${v}/${this.num(r.factors[i])}`)), edge);
        return safe(this.let_(`${v}*${this.num(k)}`), l);
      }
      case 'taper': {
        const a = AXIS[r.along], [lo, hi] = bounds(r.of), span = hi[a] - lo[a] || 1;
        const k = this.let_(`${this.num(r.start)}+${this.num(r.end - r.start)}*min(max((${p[a]}-${this.num(lo[a])})/${this.num(span)},0.0),1.0)`);
        const reach = len(...[0, 1, 2].filter(i => i !== a).map(i => Math.max(Math.abs(lo[i]), Math.abs(hi[i]))));
        const [v, l] = this.emit(r.of, this.point(...p.map((q, i) => i === a ? q : `${q}/${k}`)), edge);
        return safe(this.let_(`${v}*min(${k},1.0)`), l * (1 + reach * Math.abs(r.end - r.start) / span));
      }
      case 'mirror': return near(this.point(...p.map((v, i) => i === AXIS[r.axis] ? `abs(${v})` : v)));
      case 'repeat': return near(this.point(...p.map((v, i) => {
        const s = r.spacing[i], n = r.counts[i];
        if (!s || n === 1) return v;
        const h = n % 2 ? 0 : .5, m = (n - 1) / 2;
        return `${v}-${this.num(s)}*min(max(floor(${v}/${this.num(s)}+${this.num(.5 - h)})+${this.num(h)},${this.num(-m)}),${this.num(m)})`;
      })));
      case 'polar': {
        const s = this.num(TAU / r.count);
        const t = this.let_(`floor(atan2(${p[1]},${p[0]})/${s}+0.5)*${s}`);
        const c = this.let_(`cos(${t})`), n = this.let_(`sin(${t})`);
        return near(this.point(`${c}*${p[0]}+${n}*${p[1]}`, `${c}*${p[1]}-${n}*${p[0]}`, p[2]));
      }
      case 'waves': {
        const [base, l] = this.emit(r.of, p, false);
        const use = r.terms.map((t, i) => [t, r.rates && r.rates[i]])
          .filter(([t]) => !march || Math.abs(t[0]) >= this.smallest);
        if (!use.length) return safe(base, l);
        const wave = ([t, rate]) => `${this.num(t[0])}*${this.mode === 'exact' ? '' : `fade(${this.num(len(t[1], t[2], t[3]))})*`}${this.phase(p, t.slice(1, 4), t[4], rate)}`;
        const sum = use.map(wave).join('+');
        const slope = l + use.reduce((s, [t]) => s + Math.abs(t[0]) * len(t[1], t[2], t[3]), 0);
        if (!(march && edge)) return [this.let_(`${base}-(${sum})`), slope];
        // Away from the surface the relief cannot matter, so skip working it out.
        const high = use.reduce((s, [t]) => s + Math.abs(t[0]), 0), v = 'v' + this.n++;
        this.lines.push(`G ${v}=(${base}-${this.num(high)})*${this.num(1 / l)};`,
          `if(${base}<${this.num(3 * high)}){${v}=(${base}-(${sum}))*${this.num(1 / slope)};}`);
        return [v, 1];
      }
      case 'warp': {
        const s = r.terms.map((t, i) => this.let_(this.phase(p, t.slice(3, 6), t[6], r.rates && r.rates[i])));
        const q = p.map((v, i) => {
          const add = r.terms.map((t, j) => t[i] ? `+${this.num(t[i])}*${s[j]}` : '').join('');
          return add ? this.let_(v + add) : v;
        });
        return near(q, 1 + r.terms.reduce((a, t) => a + len(t[0], t[1], t[2]) * len(t[3], t[4], t[5]), 0));
      }
    }
    throw new Error('This engine has no translation for the shape operation "' + r.op + '".');
  }
}

export function write(recipe, mode, smallest = 0, inputs = null) {
  const w = new Writer(mode, smallest, inputs), [v, slope] = w.emit(recipe, ['x', 'y', 'z'], true);
  return { lines: w.lines, value: v, slope };
}

const cos = Math.cos, sin = Math.sin, { sqrt, abs, min, max, floor, atan2 } = Math;
/** A plain function (x, y, z, time) giving the exact value in metres. */
export function toFunction(recipe) {
  const { lines, value } = write(recipe, 'exact');
  return new Function('sqrt', 'abs', 'min', 'max', 'floor', 'atan2', 'sin', 'cos',
    `return function(x,y,z,tm){tm=tm||0;${lines.join('').replace(/\bF /g, 'const ').replace(/\bG /g, 'let ')}return ${value};}`)(
    sqrt, abs, min, max, floor, atan2, sin, cos);
}

/** GLSL source of one version of a shape, as `float name(vec3 p)`. */
export function toShader(recipe, mode, name, smallest, inputs) {
  const { lines, value } = write(recipe, mode, smallest, inputs);
  return `float ${name}(vec3 p){float x=p.x,y=p.y,z=p.z;\n${lines.join('\n').replace(/\b[FG] /g, 'float ').replace(/atan2\(/g, 'atan(')}\nreturn ${value};}\n`;
}

/** Every wave in a recipe: what fades to roughness when it is too small to see. */
export function allWaves(r) {
  if (Array.isArray(r.of)) return r.of.flatMap(allWaves);
  return [...(r.op === 'waves' ? r.terms.map(t => [Math.abs(t[0]), len(t[1], t[2], t[3])]) : []), ...(r.of ? allWaves(r.of) : [])];
}

const moves = r => Array.isArray(r.of) ? r.of.some(moves) : !!(r.rates && r.rates.some(Boolean)) || (r.of ? moves(r.of) : false);

/**
 * Split a recipe into separately drawn pieces. A hard join is the nearest of its
 * parts, and the depth test already keeps the nearest, so each part can be drawn
 * alone inside its own tight box. Outer moves become the piece's own placement,
 * so equal parts share one program.
 */
export function pieces(recipe, place = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]]) {
  const then = m => place.map(a => [0, 1, 2, 3].map(j =>
    a[0] * m[0][j] + a[1] * m[1][j] + a[2] * m[2][j] + (j === 3 ? a[3] : 0)));
  if (recipe.op === 'union') return recipe.of.flatMap(r => pieces(r, place));
  if (recipe.op === 'translate') return pieces(recipe.of, then([[1, 0, 0, recipe.delta[0]], [0, 1, 0, recipe.delta[1]], [0, 0, 1, recipe.delta[2]]]));
  if (recipe.op === 'rotate') return pieces(recipe.of, then(turn(recipe.axis, recipe.angle_rad).map(a => [...a, 0])));
  if (recipe.op === 'difference' && recipe.of[0].op === 'union') {
    return recipe.of[0].of.flatMap(r => pieces({ ...recipe, of: [r, ...recipe.of.slice(1).filter(c => meets(r, c))] }, place));
  }
  if (recipe.op === 'difference' && recipe.of.length === 1) return pieces(recipe.of[0], place);
  return [{ recipe, place, bounds: bounds(recipe), moving: moves(recipe) }];
}
function meets(a, b) {
  const [p, q] = bounds(a), [r, s] = bounds(b);
  return [0, 1, 2].every(i => p[i] <= s[i] && r[i] <= q[i]);
}
