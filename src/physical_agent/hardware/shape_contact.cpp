// Finds where equation-defined shapes touch, for MuJoCo.
//
// MuJoCo's own search for signed distance shapes drops a few dozen random points
// into the overlap of the two boxes and walks each downhill, every step. Here the
// work is split differently:
//
//   once, at load   points are laid on each surface and sorted into a tree, and a
//                   coarse table of distances is filled;
//   every step      the tree of one shape is walked against the other shape. The
//                   distance at the middle of a group says how far the whole group
//                   is from touching, so most groups are dropped after one look at
//                   the table and the equation is worked out only near the surface;
//   last            the few points left slide along their own surface to the
//                   deepest place, using the exact equations of both shapes.
//
// The equations may only climb so fast, so a distance at one place bounds it nearby.
// The table and the points only decide where to look. Every depth and direction
// handed to MuJoCo comes from the equations.
//
// Known limits: where two sharp edges cross, the direction is that of the nearer
// face, not the cross product of the edges. Features narrower than the point
// spacing on both shapes can slip through. When a thin wall is pushed past the
// middle of another, the way out is a best guess. At most eight contacts a pair.

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <memory>
#include <vector>

#include <mujoco/mujoco.h>

namespace {

constexpr double kFar = 1e30;
constexpr int kLeaf = 4, kMost = 8;

struct V { double x, y, z; };
inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V operator*(V a, double s) { return {a.x * s, a.y * s, a.z * s}; }
inline double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline double len(V a) { return std::sqrt(dot(a, a)); }
inline double at(V a, int i) { return i == 0 ? a.x : i == 1 ? a.y : a.z; }

struct Place {  // x in the outer frame = r * x + p
  double r[9]; V p;
  V out(V a) const { return turn(a) + p; }
  V turn(V a) const { return {r[0]*a.x + r[1]*a.y + r[2]*a.z, r[3]*a.x + r[4]*a.y + r[5]*a.z, r[6]*a.x + r[7]*a.y + r[8]*a.z}; }
  V back(V a) const { return {r[0]*a.x + r[3]*a.y + r[6]*a.z, r[1]*a.x + r[4]*a.y + r[7]*a.z, r[2]*a.x + r[5]*a.y + r[8]*a.z}; }
};
Place between(const Place& a, const Place& b) {  // from a's frame to b's
  Place o; V d = b.back(a.p - b.p); o.p = d;
  for (int j = 0; j < 3; j++) {
    V c = b.back({a.r[j], a.r[3 + j], a.r[6 + j]});
    o.r[j] = c.x; o.r[3 + j] = c.y; o.r[6 + j] = c.z;
  }
  return o;
}

typedef double (*Distance)(const double*);
typedef double (*Slope)(const double*, double*);

struct Node { V c; double r; int from, count, right; };  // left child follows its parent

struct Shape {
  Distance distance; Slope slope; double steep;  // most the value changes per metre
  V box_lo, box_hi, lo, hi; double gap;          // box round the shape, box of the table, point spacing
  std::vector<V> points; std::vector<Node> nodes;
  int n[3]; double cell; std::vector<float> table;

  // How far x certainly is from the surface: above zero outside it, below zero
  // inside, and zero when the table is too coarse to say.
  double nearest(V x) const {
    const V o = {std::max(std::max(box_lo.x - x.x, x.x - box_hi.x), 0.), std::max(std::max(box_lo.y - x.y, x.y - box_hi.y), 0.),
                 std::max(std::max(box_lo.z - x.z, x.z - box_hi.z), 0.)};
    const double away = len(o); if (away > 2 * cell) return away;
    int k[3]; V q;
    const double e[3] = {(x.x - lo.x) / cell, (x.y - lo.y) / cell, (x.z - lo.z) / cell};
    for (int i = 0; i < 3; i++) k[i] = std::min(std::max((int)std::lround(e[i]), 0), n[i] - 1);
    q = {lo.x + k[0] * cell, lo.y + k[1] * cell, lo.z + k[2] * cell};
    const double v = table[(size_t)(k[0] * n[1] + k[1]) * n[2] + k[2]], r = len(x - q);
    return std::max(away, v > r ? v - r : v < -r ? v + r : 0.);
  }
};

// A distance read off the table by blending its eight nearest entries. Good
// enough to rank points; false if x is off the table.
bool guess(const Shape& s, V x, double* v) {
  const double e[3] = {(x.x - s.lo.x) / s.cell, (x.y - s.lo.y) / s.cell, (x.z - s.lo.z) / s.cell}; int k[3]; double f[3];
  for (int i = 0; i < 3; i++) { if (!(e[i] >= 0 && e[i] < s.n[i] - 1)) return false; k[i] = (int)e[i]; f[i] = e[i] - k[i]; }
  const float* t = &s.table[(size_t)(k[0] * s.n[1] + k[1]) * s.n[2] + k[2]]; const int j = s.n[2], i = s.n[1] * j;
  const double a = t[0] + f[2] * (t[1] - t[0]), b = t[j] + f[2] * (t[j+1] - t[j]);
  const double c = t[i] + f[2] * (t[i+1] - t[i]), d = t[i+j] + f[2] * (t[i+j+1] - t[i+j]);
  const double g = a + f[1] * (b - a), h = c + f[1] * (d - c);
  *v = (g + f[0] * (h - g)) * s.steep; return true;
}

int split(Shape& s, int from, int to) {
  const int me = (int)s.nodes.size(); s.nodes.push_back({});
  V lo = s.points[from], hi = lo;
  for (int i = from; i < to; i++) {
    const V p = s.points[i];
    lo = {std::min(lo.x, p.x), std::min(lo.y, p.y), std::min(lo.z, p.z)};
    hi = {std::max(hi.x, p.x), std::max(hi.y, p.y), std::max(hi.z, p.z)};
  }
  const V c = (lo + hi) * 0.5, d = hi - lo; double r = 0;
  for (int i = from; i < to; i++) r = std::max(r, len(s.points[i] - c));
  Node node = {c, r, from, to - from, -1};
  if (to - from > kLeaf) {
    const int a = d.x >= d.y && d.x >= d.z ? 0 : d.y >= d.z ? 1 : 2, mid = (from + to) / 2;
    std::nth_element(s.points.begin() + from, s.points.begin() + mid, s.points.begin() + to,
                     [a](const V& p, const V& q) { return at(p, a) < at(q, a); });
    split(s, from, mid); node.right = split(s, mid, to);
  }
  s.nodes[me] = node; return me;
}

// Put points on the surface: skip every block the distance says is empty.
void lay(Shape& s, V c, V h) {
  const double p[3] = {c.x, c.y, c.z}, f = s.distance(p), reach = len(h);
  if (std::fabs(f) > s.steep * reach) return;
  const double big = std::max(h.x, std::max(h.y, h.z));
  if (big > 0.5001 * s.gap) {
    const int cut[3] = {h.x > 0.5001 * s.gap, h.y > 0.5001 * s.gap, h.z > 0.5001 * s.gap};
    const V k = {cut[0] ? h.x / 2 : h.x, cut[1] ? h.y / 2 : h.y, cut[2] ? h.z / 2 : h.z};
    for (int i = 0; i <= cut[0]; i++) for (int j = 0; j <= cut[1]; j++) for (int l = 0; l <= cut[2]; l++)
      lay(s, {cut[0] ? c.x + (2*i-1)*k.x : c.x, cut[1] ? c.y + (2*j-1)*k.y : c.y, cut[2] ? c.z + (2*l-1)*k.z : c.z}, k);
    return;
  }
  V x = c; double g[3], v = kFar;
  for (int i = 0; i < 12; i++) {
    const double q[3] = {x.x, x.y, x.z}; v = s.slope(q, g);
    if (std::fabs(v) < 1e-9) break;
    const double gg = g[0]*g[0] + g[1]*g[1] + g[2]*g[2]; if (gg < 1e-6) return;
    x = x - V{g[0], g[1], g[2]} * (v / gg);
  }
  if (std::fabs(v) < 1e-6 && len(x - c) < 1.3 * reach) s.points.push_back(x);
}

// One side of a pair: an equation shape, or one of MuJoCo's own simple ones.
struct Side {
  int type; const Shape* shape; const double* size; Place place;

  double distance(V x) const {
    const double* s = size;
    switch (type) {
      case mjGEOM_PLANE: return x.z;
      case mjGEOM_SPHERE: return len(x) - s[0];
      case mjGEOM_CAPSULE: return len({x.x, x.y, x.z - std::min(std::max(x.z, -s[1]), s[1])}) - s[0];
      case mjGEOM_BOX: {
        const double a = std::fabs(x.x) - s[0], b = std::fabs(x.y) - s[1], c = std::fabs(x.z) - s[2];
        return len({std::max(a, 0.), std::max(b, 0.), std::max(c, 0.)}) + std::min(std::max(a, std::max(b, c)), 0.);
      }
      case mjGEOM_CYLINDER: {
        const double a = std::sqrt(x.x*x.x + x.y*x.y) - s[0], b = std::fabs(x.z) - s[1];
        return std::sqrt(std::max(a, 0.)*std::max(a, 0.) + std::max(b, 0.)*std::max(b, 0.)) + std::min(std::max(a, b), 0.);
      }
    }
    const double p[3] = {x.x, x.y, x.z}; return shape->distance(p);
  }
  double bound(V x) const { return shape ? shape->nearest(x) : distance(x); }

  // Distance corrected for how fast the value climbs here, and the outward direction.
  double exact(V x, V* n) const {
    const double* s = size;
    switch (type) {
      case mjGEOM_PLANE: *n = {0, 0, 1}; return x.z;
      case mjGEOM_SPHERE: { const double l = len(x); *n = l > 0 ? x * (1 / l) : V{0, 0, 1}; return l - s[0]; }
      case mjGEOM_CAPSULE: { const V a = {x.x, x.y, x.z - std::min(std::max(x.z, -s[1]), s[1])}; const double l = len(a); *n = l > 0 ? a * (1 / l) : V{1, 0, 0}; return l - s[0]; }
      case mjGEOM_BOX: {
        const double g[3] = {x.x < 0 ? -1. : 1., x.y < 0 ? -1. : 1., x.z < 0 ? -1. : 1.}, q[3] = {g[0]*x.x - s[0], g[1]*x.y - s[1], g[2]*x.z - s[2]};
        const V o = {std::max(q[0], 0.), std::max(q[1], 0.), std::max(q[2], 0.)}; const double l = len(o);
        if (l > 0) { *n = {g[0]*o.x/l, g[1]*o.y/l, g[2]*o.z/l}; return l; }
        const int a = q[0] >= q[1] && q[0] >= q[2] ? 0 : q[1] >= q[2] ? 1 : 2;
        *n = {a == 0 ? g[0] : 0, a == 1 ? g[1] : 0, a == 2 ? g[2] : 0}; return q[a];
      }
      case mjGEOM_CYLINDER: {
        const double w = std::sqrt(x.x*x.x + x.y*x.y), a = w - s[0], b = std::fabs(x.z) - s[1], up = x.z < 0 ? -1 : 1;
        const V side = w > 0 ? V{x.x / w, x.y / w, 0} : V{1, 0, 0};
        if (a > 0 && b > 0) { const double l = std::sqrt(a*a + b*b); *n = side * (a / l) + V{0, 0, up * b / l}; return l; }
        if (a > b) { *n = side; return a; }
        *n = {0, 0, up}; return b;
      }
    }
    const double p[3] = {x.x, x.y, x.z}; double g[3]; const double v = shape->slope(p, g), l = len({g[0], g[1], g[2]});
    if (!(l > 1e-9)) { *n = {0, 0, 0}; return kFar; }
    *n = V{g[0], g[1], g[2]} * (1 / l); return v / std::max(l, 0.25);  // deep inside, where the value levels off, the slope says nothing
  }
  double gap() const { return shape ? shape->gap : 0.004; }
};

struct Touch { V x, n; double d; bool first, vague; };  // in the world frame; n points out of the shape touched
struct Try { V x; double v; };

// Slide x along A's surface to where it is deepest in B, leaving it there. Gives
// up as soon as it nears a place already found: it would only end there too.
bool settle(const Side& a, const Side& b, const Place& ab, V& x, double gap, double margin, bool first, const V* found, int count, Touch* out) {
  V na, nb; double da = a.exact(x, &na); if (da >= kFar) return false;
  x = x - na * da; double d = b.exact(ab.out(x), &nb); if (d >= kFar) return false;
  double step = 0.5 * gap;
  auto known = [&] { for (int i = 0; i < count; i++) { const V o = x - found[i]; if (dot(o, o) < 0.16 * gap * gap) return true; } return false; };
  for (int i = 0; i < 14; i++) {
    if (known()) return false;
    const V n = ab.back(nb), t = n - na * dot(n, na); const double l = len(t);
    if (l * step < 1e-5 || d - 2 * step * l > margin + gap) break;
    V y = x - t * (step / l), my, mb; double e = a.exact(y, &my); if (e >= kFar) break;
    y = y - my * e; if (std::fabs(e) > 2e-5) { V mz; e = a.exact(y, &mz); if (e < kFar) { y = y - mz * e; my = mz; } }
    const double f = b.exact(ab.out(y), &mb);
    if (f < d - 1e-9) { x = y; na = my; nb = mb; d = f; } else step *= 0.35;
  }
  if (d > margin || known()) return false;
  bool vague = false;
  if (d < -1e-4) {
    // At the middle of a thin wall or past it, the nearest way out may be the
    // far side. Go back out the way it came in, and measure that instead.
    vague = dot(na, ab.back(nb)) > 0.3;
    if (!vague) { const double in = -0.2 * d; V n; vague = b.exact(ab.out(x) - nb * in, &n) > d - 0.4 * in; }
    if (vague) {
      double t = 0, f = b.distance(ab.out(x)), in = 0, deep = f; V n = nb;
      for (int i = 0; i < 40 && f < -1e-6; i++) { in = t; deep = f; t -= std::min(f, -1e-5); f = b.distance(ab.out(x - na * t)); }
      if (f < -1e-6) return false;
      for (int i = 0; i < 4 && f > 1e-6; i++) {  // stepped just outside: the surface is between the last two
        const double m = t - (t - in) * f / (f - deep), g = b.distance(ab.out(x - na * m));
        if (g < 0) { in = m; deep = g; } else { t = m; f = g; }
      }
      if (b.exact(ab.out(x - na * t), &n) >= kFar) return false;
      d = -t; nb = ab.turn(na) * -1.;
    }
  }
  *out = {b.place.out(ab.out(x)), b.place.turn(nb), d, first, vague}; return true;
}

void look(const Side& a, const Side& b, double margin, bool first, std::vector<Try>& tries, std::vector<Touch>& touches) {
  const Place ab = between(a.place, b.place); const double gap = a.gap(), near = margin + 0.6 * gap;
  tries.clear();
  const bool rough = b.shape && b.shape->cell < 0.75 * gap;
  auto one = [&](V x) {
    const V y = ab.out(x); double v;
    if (!rough || !guess(*b.shape, y, &v)) { if (b.bound(y) > near) return; v = b.distance(y); }
    if (v < near * (b.shape ? b.shape->steep : 1.)) tries.push_back({x, v});
  };
  if (a.shape) {
    const Shape& s = *a.shape; int stack[64], top = 0; if (!s.nodes.empty()) stack[top++] = 0;
    while (top) {
      const int i = stack[--top]; const Node& q = s.nodes[i]; const V y = ab.out(q.c);
      if (b.bound(y) > q.r + near) continue;
      if (q.right < 0) { for (int k = q.from; k < q.from + q.count; k++) one(s.points[k]); continue; }
      stack[top++] = q.right; stack[top++] = i + 1;
    }
  } else {
    const double* s = a.size;
    if (a.type == mjGEOM_SPHERE || a.type == mjGEOM_CAPSULE) {
      const int k = a.type == mjGEOM_SPHERE ? 1 : std::min(3 + (int)(s[1] / std::max(s[0], 1e-6) * 2), 24);
      for (int i = 0; i < k; i++) {
        const V c = {0, 0, k == 1 ? 0. : s[1] * (2. * i / (k - 1) - 1)}; V n; const double d = b.exact(ab.out(c), &n);
        if (d < kFar && d - s[0] < near) tries.push_back({c - ab.back(n) * s[0], d - s[0]});
      }
    } else if (a.type == mjGEOM_BOX) {
      for (int e = 0; e < 3; e++) {
        const int f = (e + 1) % 3, g = (e + 2) % 3, k = std::min(2 + (int)(2 * s[e] / gap / 2), 24);
        for (int c = 0; c < 4; c++) for (int i = 0; i < k; i++) {
          double p[3]; p[e] = s[e] * (2. * i / (k - 1) - 1); p[f] = c & 1 ? s[f] : -s[f]; p[g] = c & 2 ? s[g] : -s[g]; one({p[0], p[1], p[2]});
        }
      }
    } else if (a.type == mjGEOM_CYLINDER) {
      for (int i = 0; i < 32; i++) { const double t = i * mjPI / 16, c = s[0] * std::cos(t), w = s[0] * std::sin(t); one({c, w, s[1]}); one({c, w, -s[1]}); }
    }
  }
  if (tries.empty()) return;
  // The deepest, then those farthest from what is already chosen.
  static thread_local std::vector<double> away; away.assign(tries.size(), kFar);
  V found[kMost]; int count = 0;
  size_t pick = 0; for (size_t i = 1; i < tries.size(); i++) if (tries[i].v < tries[pick].v) pick = i;
  for (int k = 0; k < kMost; k++) {
    Touch t; const V from = tries[pick].x; V x = from; if (settle(a, b, ab, x, gap, margin, first, found, count, &t)) { touches.push_back(t); found[count++] = x; }
    const V slid = x - from; const double pit = dot(slid, slid);  // everything this near drains to the same place
    size_t next = 0; double most = 0;
    for (size_t i = 0; i < tries.size(); i++) { const V d = tries[i].x - from, e = tries[i].x - x; away[i] = dot(e, e) <= pit ? 0. : std::min(away[i], dot(d, d)); if (away[i] > most) { most = away[i]; next = i; } }
    if (most < gap * gap) break;
    pick = next;
  }
}

std::vector<std::unique_ptr<Shape>> shapes;  // by MuJoCo plugin slot
mjfCollision before[mjNGEOMTYPES];
bool on = false;
int most_contacts = 8;

const Shape* shape_of(const mjModel* m, int g) {
  if (m->geom_type[g] != mjGEOM_SDF || m->geom_plugin[g] < 0) return nullptr;
  const int slot = m->plugin[m->geom_plugin[g]];
  return slot >= 0 && slot < (int)shapes.size() ? shapes[slot].get() : nullptr;
}

int collide(const mjModel* m, mjData* d, mjPreContact* con, int g1, int g2, mjtNum margin) {
  Side s[2]; const int g[2] = {g1, g2};
  for (int i = 0; i < 2; i++) {
    s[i].type = m->geom_type[g[i]]; s[i].shape = shape_of(m, g[i]); s[i].size = m->geom_size + 3 * g[i];
    if (s[i].type == mjGEOM_SDF && !s[i].shape) return before[m->geom_type[g1]](m, d, con, g1, g2, margin);
    std::memcpy(s[i].place.r, d->geom_xmat + 9 * g[i], sizeof s[i].place.r);
    const mjtNum* p = d->geom_xpos + 3 * g[i]; s[i].place.p = {p[0], p[1], p[2]};
  }
  static thread_local std::vector<Try> tries; static thread_local std::vector<Touch> touches; touches.clear();
  if (s[0].type != mjGEOM_PLANE) look(s[0], s[1], margin, true, tries, touches);
  look(s[1], s[0], margin, false, tries, touches);
  // Deepest first, but clear ones before vague ones, which go by the shortest way
  // out. A shallower one beside it, pointing elsewhere, is the same
  // corner seen from the wrong side; one in the same spot is a repeat.
  std::sort(touches.begin(), touches.end(), [](const Touch& a, const Touch& b) { return a.vague != b.vague ? b.vague : a.vague ? a.d > b.d : a.d < b.d; });
  const double gap = std::min(s[0].gap(), s[1].gap());
  const int most = std::min(most_contacts, m->opt.sdf_initpoints);  // all the room MuJoCo leaves for them
  Touch kept[mjMAXCONPAIR * 2]; int n = 0;
  for (const Touch& t : touches) {
    const V way = t.first ? t.n * -1. : t.n; bool drop = false;
    for (int i = 0; i < n && !drop; i++) {
      const V o = kept[i].first ? kept[i].n * -1. : kept[i].n; const double l = len(t.x - kept[i].x), same = dot(way, o);
      drop = l < 0.5 * gap || ((t.vague ? same < 0.5 : kept[i].first != t.first && same < 0.9) && l < std::max(gap, 4 * std::fabs(kept[i].d)));
    }
    if (!drop && n < mjMAXCONPAIR * 2) kept[n++] = t;
  }
  // Keep the deepest and then the widest spread, so a flat face rests on its rim.
  int used[mjMAXCONPAIR], count = 0; double apart[mjMAXCONPAIR * 2]; std::fill(apart, apart + n, kFar);
  for (int pick = 0; count < most && pick >= 0 && n;) {
    used[count++] = pick; const V x = kept[pick].x; pick = -1; double far = 1e-12;
    for (int i = 0; i < n; i++) { const V q = kept[i].x - x; apart[i] = std::min(apart[i], dot(q, q)); if (apart[i] > far) { far = apart[i]; pick = i; } }
  }
  for (int i = 0; i < count; i++) {
    const Touch& t = kept[used[i]]; const V way = t.first ? t.n * -1. : t.n, p = t.x - t.n * (0.5 * t.d);
    con[i].dist = t.d; con[i].pos[0] = p.x; con[i].pos[1] = p.y; con[i].pos[2] = p.z;
    con[i].normal[0] = way.x; con[i].normal[1] = way.y; con[i].normal[2] = way.z; mju_zero3(con[i].tangent);
  }
  return count;
}

}  // namespace

extern "C" {

// Returns how many surface points were laid, or -1 if the plugin is unknown.
int franklin_shape_add(const char* plugin, Distance distance, Slope slope, double steep,
                       const double lo[3], const double hi[3], double gap, int cells) {
  int slot = -1; if (!mjp_getPlugin(plugin, &slot) || slot < 0) return -1;
  std::unique_ptr<Shape> s(new Shape); s->distance = distance; s->slope = slope; s->steep = steep; s->gap = gap;
  const V a = {lo[0], lo[1], lo[2]}, b = {hi[0], hi[1], hi[2]}, c = (a + b) * 0.5, h = (b - a) * 0.5 + V{gap, gap, gap} * 0.05;
  lay(*s, c, h); if (s->points.empty()) return 0;
  split(*s, 0, (int)s->points.size());
  const double big = 2 * std::max(h.x, std::max(h.y, h.z)); s->cell = big / cells;
  // Reach a little past the shape: that is where most near misses are.
  const V o = V{1, 1, 1} * (2 * s->cell); s->box_lo = a; s->box_hi = b; s->lo = a - o; s->hi = b + o; const V e = s->hi - s->lo;
  for (int i = 0; i < 3; i++) s->n[i] = (int)std::ceil(at(e, i) / s->cell) + 1;
  s->table.resize((size_t)s->n[0] * s->n[1] * s->n[2]); size_t k = 0;
  for (int i = 0; i < s->n[0]; i++) for (int j = 0; j < s->n[1]; j++) for (int l = 0; l < s->n[2]; l++) {
    const double p[3] = {s->lo.x + i * s->cell, s->lo.y + j * s->cell, s->lo.z + l * s->cell};
    s->table[k++] = (float)(distance(p) / steep * (1 - 1e-6));
  }
  const int count = (int)s->points.size();
  if ((int)shapes.size() <= slot) shapes.resize(slot + 1);
  shapes[slot] = std::move(s); return count;
}

// Take over pairs with an equation shape in them, or hand them back to MuJoCo.
void franklin_shape_use(int yes) {
  const int kinds[6] = {mjGEOM_PLANE, mjGEOM_SPHERE, mjGEOM_CAPSULE, mjGEOM_CYLINDER, mjGEOM_BOX, mjGEOM_SDF};
  if ((yes != 0) == on) return;
  for (int k : kinds) {
    if (yes) { before[k] = mjCOLLISIONFUNC[k][mjGEOM_SDF]; mjCOLLISIONFUNC[k][mjGEOM_SDF] = collide; }
    else mjCOLLISIONFUNC[k][mjGEOM_SDF] = before[k];
  }
  on = yes != 0;
}

void franklin_shape_most(int n) { most_contacts = std::min(std::max(n, 1), 24); }

}
