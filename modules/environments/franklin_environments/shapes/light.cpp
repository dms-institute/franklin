// Works out the bounced daylight of a room by following light paths through the
// same recipes the picture and the physics use. Prints a grid: for each point,
// brightness and main direction for red, green and blue.
//   shapes.inc : one distance function per piece, and a table of boxes, places
//                and colours, both written by light.mjs
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <vector>
#include <thread>
#include <atomic>
struct vec3 { float x, y, z; vec3(float a = 0) : x(a), y(a), z(a) {} vec3(float a, float b, float c) : x(a), y(b), z(c) {} float operator[](int i) const { return i == 0 ? x : i == 1 ? y : z; } };
static inline vec3 operator+(vec3 a, vec3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static inline vec3 operator-(vec3 a, vec3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static inline vec3 operator*(vec3 a, vec3 b) { return {a.x * b.x, a.y * b.y, a.z * b.z}; }
static inline float dot(vec3 a, vec3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline vec3 normalize(vec3 a) { return a * vec3(1 / std::sqrt(dot(a, a))); }
static inline float max(float a, float b) { return a > b ? a : b; }
static inline float min(float a, float b) { return a < b ? a : b; }
static inline float clamp(float v, float a, float b) { return min(max(v, a), b); }
static inline float abs(float a) { return std::fabs(a); }
static inline float sqrt(float a) { return std::sqrt(a); }
static inline float sin(float a) { return sinf(a); }
static inline float cos(float a) { return cosf(a); }
static inline float atan(float a, float b) { return atan2f(a, b); }
static inline float pow(float a, float b) { return powf(a, b); }
static inline float floor(float a) { return floorf(a); }
static inline float length(vec3 a) { return std::sqrt(dot(a, a)); }
static inline float smoothstep(float a, float b, float x) { float t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); }
static inline vec3 mix(vec3 a, vec3 b, float t) { return a + (b - a) * vec3(t); }
static const float tm = 0;
static inline float fade(float) { return 0; }  // fine relief does not change bounced light
struct Piece { float (*f)(vec3); vec3 lo, hi; float m[12]; vec3 albedo; float through; };
#include "shapes.inc"
#include "sky.inc"
static const int N = sizeof(PIECES) / sizeof(PIECES[0]);
static inline vec3 into(const float *m, vec3 d) { return {m[0] * d.x + m[4] * d.y + m[8] * d.z, m[1] * d.x + m[5] * d.y + m[9] * d.z, m[2] * d.x + m[6] * d.y + m[10] * d.z}; }
static inline vec3 outof(const float *m, vec3 d) { return {m[0] * d.x + m[1] * d.y + m[2] * d.z, m[4] * d.x + m[5] * d.y + m[6] * d.z, m[8] * d.x + m[9] * d.y + m[10] * d.z}; }
struct Hit { float t = 1e9f; int i = -1; };
static float WLO[4096][3], WHI[4096][3];
static Hit cast(vec3 o, vec3 d, float far, bool any) {
  struct C { float t; int i; } c[256]; int n = 0; vec3 iv(1 / d.x, 1 / d.y, 1 / d.z);
  for (int i = 0; i < N; i++) {
    float a = (WLO[i][0] - o.x) * iv.x, b = (WHI[i][0] - o.x) * iv.x, t0 = min(a, b), t1 = max(a, b);
    a = (WLO[i][1] - o.y) * iv.y; b = (WHI[i][1] - o.y) * iv.y; t0 = max(t0, min(a, b)); t1 = min(t1, max(a, b));
    a = (WLO[i][2] - o.z) * iv.z; b = (WHI[i][2] - o.z) * iv.z; t0 = max(max(t0, min(a, b)), 0); t1 = min(t1, max(a, b));
    if (t1 >= t0 && t0 < far && n < 256) c[n++] = {t0, i};
  }
  std::sort(c, c + n, [](const C &a, const C &b) { return a.t < b.t; });
  Hit h; h.t = far;
  for (int k = 0; k < n && c[k].t < h.t; k++) {
    const Piece &p = PIECES[c[k].i]; vec3 q = into(p.m, o - vec3(p.m[3], p.m[7], p.m[11])), r = into(p.m, d);
    float t0 = 0, t1 = h.t; for (int a = 0; a < 3; a++) { float u = (p.lo[a] - q[a]) / r[a], v = (p.hi[a] - q[a]) / r[a]; t0 = max(t0, min(u, v)); t1 = min(t1, max(u, v)); }
    for (int s = 0; s < 90 && t0 <= t1; s++) { float v = p.f(q + r * vec3(t0)); if (v < 0.0006f + 0.0004f * t0) { h.t = t0; h.i = c[k].i; if (any) return h; break; } t0 += v; }
  }
  return h;
}
static uint64_t mixbits(uint64_t z) { z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ull; z = (z ^ (z >> 27)) * 0x94d049bb133111ebull; return z ^ (z >> 31); }
struct Rng { uint64_t s; float operator()() { s += 0x9e3779b97f4a7c15ull; return (mixbits(s) >> 40) * 5.9604645e-8f; } };
struct Cell { float c[3][4]; };
static int G[3];
static std::vector<Cell> grid, fresh; static std::vector<float> bad;
static vec3 irradiance(vec3 p, vec3 n) {
  float g[3] = {p.x / ROOM.x * G[0] - .5f, p.y / ROOM.y * G[1] - .5f, p.z / ROOM.z * G[2] - .5f}; int b[3]; float f[3];
  for (int a = 0; a < 3; a++) { g[a] = clamp(g[a], 0, G[a] - 1.001f); b[a] = (int)g[a]; f[a] = g[a] - b[a]; }
  float o[3] = {0, 0, 0};
  for (int k = 0; k < 8; k++) { float w = 1; int q[3]; for (int a = 0; a < 3; a++) { int u = k >> a & 1; w *= u ? f[a] : 1 - f[a]; q[a] = b[a] + u; }
    const Cell &c = grid[(q[2] * G[1] + q[1]) * G[0] + q[0]]; for (int s = 0; s < 3; s++) o[s] += w * (c.c[s][0] + c.c[s][1] * n.x + c.c[s][2] * n.y + c.c[s][3] * n.z); }
  return {max(o[0], 0), max(o[1], 0), max(o[2], 0)};
}
static vec3 gather(vec3 o, vec3 d, int pass, float *back) {
  Hit h = cast(o, d, 30, false); if (h.i < 0) return sky(d);
  const Piece &p = PIECES[h.i]; vec3 at = o + d * vec3(h.t), q = into(p.m, at - vec3(p.m[3], p.m[7], p.m[11])); const float e = .0007f;
  vec3 n(p.f(q + vec3(e, 0, 0)) - p.f(q - vec3(e, 0, 0)), p.f(q + vec3(0, e, 0)) - p.f(q - vec3(0, e, 0)), p.f(q + vec3(0, 0, e)) - p.f(q - vec3(0, 0, e)));
  if (dot(n, n) < 1e-14f) return vec3(0); n = normalize(outof(p.m, n)); if (h.t < .004f) *back += 1; if (dot(n, d) > 0) n = n * vec3(-1);
  vec3 L(0), s = at + n * vec3(.004f); float nl = dot(n, sun);
  if (nl > 0) { if (cast(s, sun, 9, true).i < 0) L = L + sunC * vec3(nl); }
  else if (p.through > 0) { if (cast(at - n * vec3(.012f), sun, 9, true).i < 0) L = L + sunC * vec3(-nl * p.through * .6f); }
  vec3 l = lamp - s; float dd = dot(l, l), r = std::sqrt(dd); l = l * vec3(1 / r); float ll = dot(n, l);
  if (ll > 0 && cast(s, l, r - .05f, true).i < 0) L = L + lampC * vec3(ll / max(dd, .02f));
  if (pass) L = L + irradiance(at + n * vec3(.06f), n);
  return p.albedo * L;
}
int main(int c, char **v) {
  int rays = atoi(v[1]), passes = atoi(v[2]), last = atoi(v[6]); for (int a = 0; a < 3; a++) G[a] = atoi(v[3 + a]); size_t M = (size_t)G[0] * G[1] * G[2]; grid.resize(M); fresh.resize(M); bad.resize(M);
  for (int i = 0; i < N; i++) for (int a = 0; a < 3; a++) { const Piece &p = PIECES[i]; float mid = p.m[a * 4 + 3], ext = 0; for (int j = 0; j < 3; j++) { mid += p.m[a * 4 + j] * (p.lo[j] + p.hi[j]) / 2; ext += std::fabs(p.m[a * 4 + j]) * (p.hi[j] - p.lo[j]) / 2; } WLO[i][a] = mid - ext; WHI[i][a] = mid + ext; }
  int T = max(1.f, (float)std::thread::hardware_concurrency()); if (getenv("THREADS")) T = atoi(getenv("THREADS"));
  for (int pass = 0; pass < passes; pass++) {
    if (pass == passes - 1) rays = last;  // the pass that is kept gets far more directions
    std::atomic<size_t> next{0}; std::vector<std::thread> team;
    for (int t = 0; t < T; t++) team.emplace_back([&] { for (size_t i; (i = next.fetch_add(64)) < M;) for (size_t j = i; j < std::min(i + 64, M); j++) {
      int x = j % G[0], y = j / G[0] % G[1], z = j / G[0] / G[1]; vec3 o((x + .5f) * ROOM.x / G[0], (y + .5f) * ROOM.y / G[1], (z + .5f) * ROOM.z / G[2]); Rng r{mixbits(j + 77)}; Cell s{}; float back = 0, turn = r(), lift = r();
      for (int k = 0; k < rays; k++) { // evenly spread directions, turned differently at each point
        float cz = 1 - 2 * (k + lift) / rays, a = 6.2831853f * std::fmod(k * .61803399f + turn, 1.f), sz = std::sqrt(max(0, 1 - cz * cz)); vec3 d(sz * std::cos(a) + 1e-6f, sz * std::sin(a) + 1e-6f, cz + 1e-6f), L = gather(o, d, pass, &back);
        for (int q = 0; q < 3; q++) { float l = min(L[q], 30) / rays; s.c[q][0] += l; s.c[q][1] += 2 * l * d.x; s.c[q][2] += 2 * l * d.y; s.c[q][3] += 2 * l * d.z; } }
      fresh[j] = s; bad[j] = back / rays; } });
    for (auto &t : team) t.join();
    // Points buried in furniture see nothing: borrow from the open points next to them.
    std::vector<char> ok(M); for (size_t j = 0; j < M; j++) ok[j] = bad[j] < .3f;
    for (int round = 0; round < 8; round++) { auto was = ok; for (size_t j = 0; j < M; j++) if (!was[j]) { int p[3] = {int(j % G[0]), int(j / G[0] % G[1]), int(j / G[0] / G[1])}; Cell s{}; float w = 0;
      for (int k = 0; k < 27; k++) { int q[3] = {p[0] + k % 3 - 1, p[1] + k / 3 % 3 - 1, p[2] + k / 9 - 1}; if (q[0] < 0 || q[1] < 0 || q[2] < 0 || q[0] >= G[0] || q[1] >= G[1] || q[2] >= G[2]) continue; size_t m = (q[2] * G[1] + q[1]) * (size_t)G[0] + q[0]; if (!was[m]) continue; w++; for (int a = 0; a < 12; a++) s.c[a / 4][a % 4] += fresh[m].c[a / 4][a % 4]; }
      if (w) { for (int a = 0; a < 12; a++) s.c[a / 4][a % 4] /= w; fresh[j] = s; ok[j] = 1; } } }
    // Keep the direction part from outweighing the brightness, which would make light negative.
    for (auto &s : fresh) for (int q = 0; q < 3; q++) { float l = std::sqrt(s.c[q][1] * s.c[q][1] + s.c[q][2] * s.c[q][2] + s.c[q][3] * s.c[q][3]), m = .95f * s.c[q][0]; if (l > m && l > 0) for (int a = 1; a < 4; a++) s.c[q][a] *= m / l; }
    // A light blur over neighbouring points removes the last of the speckle.
    if (pass == passes - 1) for (int a = 0, step = 1; a < 3; step *= G[a++]) { auto was = fresh; for (size_t j = 0; j < M; j++) { int p = j / step % G[a]; const Cell &l = was[p ? j - step : j], &r = was[p < G[a] - 1 ? j + step : j]; for (int k = 0; k < 12; k++) fresh[j].c[k / 4][k % 4] = .5f * was[j].c[k / 4][k % 4] + .25f * (l.c[k / 4][k % 4] + r.c[k / 4][k % 4]); } }
    grid.swap(fresh); double m = 0; for (auto &s : grid) m += s.c[1][0] / M; fprintf(stderr, "pass %d mean light %.4f\n", pass + 1, m);
  }
  fwrite(grid.data(), sizeof(Cell), M, stdout);
}
