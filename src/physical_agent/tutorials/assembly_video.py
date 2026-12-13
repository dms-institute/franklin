"""Offscreen, geometry-driven assembly cinematography and synchronized narration."""

from __future__ import annotations

import math
import re
import subprocess
import textwrap
import wave
from pathlib import Path

import moderngl as gl
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .motion import bounds, compile_plan, parts_from_scene, transform, unit
from .video import _speak, _stamp

FPS = 24
VERTEX = """
#version 330
uniform mat3 view, rotation;
uniform vec3 shift, target;
uniform float span, depth;
in vec3 pos, normal, color;
out vec3 N, base;
out float distanceZ;
void main() {
    vec3 q = view * (rotation * pos + shift - target);
    gl_Position=vec4(q.x*1.125/span+.33,q.y*2./span,-q.z/depth,1.);
    N=view * rotation * normal;
    base=color;
    distanceZ=q.z;
}
"""
FRAGMENT = """
#version 330
in vec3 N, base;
in float distanceZ;
uniform float highlight, slice;
out vec4 pixel;
void main(){
    if(distanceZ>slice) discard;
    vec3 n=normalize(N);
    if(n.z<0.) n=-n;
    vec3 light=normalize(vec3(-.55,.85,.65));
    float diffuse=.54+.20*n.y+.38*max(0.,dot(light,n));
    float spec=.19*pow(max(0.,dot(n,normalize(light+vec3(0.,0.,1.)))),24.);
    vec3 paint=mix(base,vec3(.05,.77,.66),highlight);
    pixel=vec4(paint*diffuse+spec+.07*pow(1.-n.z,4.),1.);
}
"""


def ease(x):
    x = max(0, min(1, x))
    return x * x * (3 - 2 * x)


def camera(eye):
    z = unit(eye)
    x = unit(np.cross([0, 0, 1], z))
    return np.array([x, np.cross(z, x), z])


def corners(box):
    return box[0] + np.array(list(np.ndindex(2, 2, 2))) * (box[1] - box[0])


def mesh_data(solids):
    arrays = []
    for s in solids:
        v = s.vertices[s.triangles]
        normals = np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0])
        color = np.frombuffer(bytes.fromhex(s.color.lstrip("#")), dtype=np.uint8) / 255.0
        arrays.append(
            np.column_stack(
                (v.reshape(-1, 3), np.repeat(normals, 3, axis=0), np.tile(color, (len(v) * 3, 1)))
            )
        )
    return np.vstack(arrays).astype("f4")


class Stage:
    def __init__(self, parts, plan):
        try:
            self.ctx = gl.create_standalone_context(backend="egl")
        except Exception as exc:
            raise RuntimeError(f"Offscreen OpenGL unavailable: {exc}") from exc
        self.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.target = self.ctx.simple_framebuffer((1280, 720), components=3, samples=4)
        self.output = self.ctx.simple_framebuffer((1280, 720), components=3)
        self.ctx.enable(gl.DEPTH_TEST)
        self.parts = parts
        self.routes = {}
        for step in plan:
            for track in step["tracks"]:
                if track["kind"] == "wire":
                    key = track["object_id"]
                    self.routes[key] = np.asarray(track["path_m"])

        self.boxes = {key: bounds(s.box for s in solids) for key, solids in parts.items()}
        self.scene = bounds(self.boxes.values())
        self.scale = np.linalg.norm(self.scene[1] - self.scene[0])
        self.drawables = {}
        for key, solids in parts.items():
            groups = [[s] for s in solids] if key in self.routes else [solids]
            self.drawables[key] = []
            for group in groups:
                buf = self.ctx.buffer(mesh_data(group).tobytes())
                self.drawables[key].append(
                    self.ctx.vertex_array(
                        self.program, [(buf, "3f 3f 3f", "pos", "normal", "color")]
                    )
                )
        fonts = Path(__file__).parents[1] / "hardware/static/fonts"
        self.fonts = {
            size: ImageFont.truetype(str(fonts / f"IBMPlex{family}.ttf"), size)
            for family, size in [
                ("Sans-SemiBold", 42),
                ("Sans-SemiBold", 23),
                ("Sans-Regular", 24),
                ("Mono-Regular", 17),
            ]
        }

    def matrix(self, key, value):
        self.program[key].write(np.asarray(value.T, dtype="f4").tobytes())

    def shot(self, step, track, visible):
        active = [track["object_id"]] if track else step["focus"]
        focus = bounds(self.boxes[k] for k in active) if active else self.scene
        moving = track and track["kind"] not in {"wire", "review"}
        axis = np.array(track["axis"]) if moving else np.zeros(3)
        if moving:
            start = focus + axis * track["travel_m"]
            area = bounds([focus, start])
        else:
            area = focus

        # Score azimuths for unobstructed target area and visible approach travel.
        def view_score(angle):
            view = camera([math.sin(angle), -math.cos(angle), 0.65])
            pts = corners(focus) @ view.T
            lo, hi = pts.min(0), pts.max(0)
            score = abs(view[2] @ axis) * 0.65
            for k in visible:
                if k in active:
                    continue
                other = corners(self.boxes[k]) @ view.T
                if other[:, 2].max() <= (lo[2] + hi[2]) / 2:
                    continue
                overlap = np.minimum(hi, other.max(0)) - np.maximum(lo, other.min(0))
                score += np.maximum(overlap[:2], 0).prod() / max(1e-12, (hi - lo)[:2].prod())
            return score

        angle = min(
            [0.54, -0.54, 2.55, -2.55, 0.16, 1.22, -1.22],
            key=lambda a: view_score(a) + 0.17 * abs(a - 0.54),
        )
        view = camera([math.sin(angle), -math.cos(angle), 0.65])
        width, height, _ = np.ptp(corners(area) @ view.T, axis=0)
        span = max(width * 1.20, height * 1.4, self.scale * 0.52)
        if not track and not active:
            span *= 1.13
        cut = bool(
            track and moving and (track["kind"] in {"bolt", "screw"} or view_score(angle) > 1.3)
        )
        return active, area.mean(0), span, angle, cut, focus.mean(0)

    def render(self, shot, visible, track, p, local):
        active, center, span, angle, cut, seat = shot
        angle += (0.14 if track else 0.5) * (local - 0.5)
        reveal = ease((local - 0.20) / 0.16) * ease((0.90 - local) / 0.13) if cut else 0
        if track:
            # Begin and end with enough context to locate this joint in the whole.
            blend = 1 - ease(local / 0.24) * ease((1 - local) / 0.18)
            context = max(span, self.scale * 1.18)
            center = center * (1 - blend) + self.scene.mean(0) * blend
            span = span * (1 - blend) + context * blend
        view = camera([math.sin(angle), -math.cos(angle), 0.65])
        self.target.use()
        self.target.clear(0.935, 0.948, 0.945, 1)
        self.matrix("view", view)
        self.program["target"].value = tuple(center)
        self.program["span"].value = span
        self.program["depth"].value = max(4 * self.scale, span * 4)
        for key in visible:
            selected = key in active
            self.program["highlight"].value = 0.48 if selected else 0
            clip = (
                (seat - center) @ view[2] + 0.015 * span + (1 - reveal) * self.scale
                if reveal and not selected
                else 1e20
            )
            self.program["slice"].value = clip
            rot, shift = np.eye(3), np.zeros(3)
            moving = track and track["object_id"] == key
            if moving and track["kind"] not in {"review", "wire"}:
                rot, shift = transform(track, p)
            for i, vao in enumerate(self.drawables[key]):
                if moving and key in self.routes:
                    path = self.routes[key]
                    lengths = np.linalg.norm(np.diff(path, axis=0), axis=1)
                    frac = np.clip((p * lengths.sum() - lengths[:i].sum()) / lengths[i], 0, 1)
                    if frac == 0:
                        continue
                    axis = unit(path[i + 1] - path[i])
                    rot = np.eye(3) + (frac - 1) * np.outer(axis, axis)
                    shift = path[i] - rot @ path[i]
                self.matrix("rotation", rot)
                self.program["shift"].value = tuple(shift)
                vao.render()
        self.ctx.copy_framebuffer(self.output, self.target)
        return Image.frombytes("RGB", (1280, 720), self.output.read(alignment=1)).transpose(
            Image.Transpose.FLIP_TOP_BOTTOM
        )

    def overlay(self, image, number, count, heading, detail, tag, progress, preview):
        draw = ImageDraw.Draw(image)
        ink, teal = "#102f40", "#006c63"
        draw.rectangle((0, 0, 422, 720), fill="#edf3f2")
        draw.text((46, 44), "FRANKLIN", font=self.fonts[23], fill=ink)
        draw.text(
            (165, 48),
            "/  DESIGN PREVIEW" if preview else "/  ASSEMBLY",
            font=self.fonts[17],
            fill=teal,
        )
        draw.text((46, 171), f"STEP  {number:02}  /  {count:02}", font=self.fonts[17], fill=teal)
        lines = textwrap.wrap(heading, 15, max_lines=4, placeholder="…")
        draw.multiline_text((44, 216), "\n".join(lines), font=self.fonts[42], spacing=2, fill=ink)
        draw.multiline_text(
            (46, 443),
            "\n".join(textwrap.wrap(detail, 26, max_lines=5, placeholder="…")),
            font=self.fonts[24],
            fill="#34505c",
            spacing=6,
        )
        draw.text((46, 608), tag, font=self.fonts[17], fill=teal)
        draw.rounded_rectangle((46, 655, 371, 660), radius=2, fill="#c1d3d2")
        draw.rounded_rectangle((46, 655, 46 + 325 * progress, 660), radius=2, fill=teal)
        return image


def encode(records, objects, work, engine, preview=False):
    parts = parts_from_scene(objects)
    plan = compile_plan(records, parts, objects)
    try:
        stage = Stage(parts, plan)
    except gl.Error as exc:
        raise RuntimeError(f"OpenGL initialization failed: {exc}") from exc
    labels = {
        obj.get("object_id") or obj.get("instance_id"): obj.get("label") or obj.get("part_id")
        for obj in objects
    }
    chapters, cues, shots = [], [], []
    frames = 0
    with wave.open(str(work / "voice.wav"), "wb") as audio:
        audio.setparams((1, 2, 24000, 0, "NONE", ""))
        for i, (record, step) in enumerate(zip(records, plan, strict=True)):
            chapters.append(
                dict(operation_id=step["operation_id"], start_ms=round(frames * 1000 / FPS))
            )
            tracks = step["tracks"]
            visible = step["installed"][: -len(tracks)] if tracks else step["installed"].copy()
            if not tracks:
                visible = (
                    list(parts)
                    if i == 0 or i == len(plan) - 1
                    else list(dict.fromkeys(visible + step["focus"]))
                )
            words = record.get("description") or record["operation_id"].replace("_", " ")
            for j, track in enumerate(tracks or [None]):
                name = track["object_id"] if track else None
                if name:
                    visible.append(name)
                if not visible:
                    visible = list(parts)
                detail = (
                    labels.get(name)
                    or name
                    or ("Review the highlighted parts" if step["focus"] else "Assembly overview")
                ).replace("_", " ")
                kind = track["kind"] if track else "inspect"
                if kind == "review":
                    detail = track["reason"] + ". Final position only."
                script = words if j == 0 else detail
                if preview and track and kind not in {"review", "wire"}:
                    axis = tuple(track["axis"])
                    direction = {
                        (0, 0, 1): "above",
                        (0, 0, -1): "below",
                        (1, 0, 0): "the right",
                        (-1, 0, 0): "the left",
                        (0, -1, 0): "the front",
                        (0, 1, 0): "behind",
                    }.get(axis)
                    if direction:
                        script = f"The {words.lower()} approaches from {direction}."
                        if detail.lower() == words.lower():
                            detail = f"Approach from {direction}."
                        if kind == "slide":
                            script = f"The {words.lower()} slides into place from {direction}."
                if track and kind in {"screw", "bolt"}:
                    n = track["engagement_m"] / track["pitch_m"]
                    detail = f"{n:.2f} turns · {track['pitch_m'] * 1000:g} mm pitch"
                    script = script.rstrip(".") + f". {n:g} turns to the modeled position."
                if kind == "review" and j == 0:
                    script = script.rstrip(".") + ". Final position only. Check the approach."
                script = re.sub(r"\s+", " ", script).strip()
                samples = b""
                if engine:
                    rate, samples = _speak(engine, script, work / "line.wav")
                    # Resample the mono clip to an integral number of samples per frame.
                    src = np.frombuffer(samples, dtype="<i2")
                    samples = (
                        np.interp(np.arange(0, len(src), rate / 24000), np.arange(len(src)), src)
                        .astype("<i2")
                        .tobytes()
                    )
                turns = track.get("engagement_m", 0) / track.get("pitch_m", 1) if track else 0
                length = math.ceil(
                    FPS
                    * max(3.3, len(script.split()) / 2.5, len(samples) / 48000 + 0.55, turns * 1.25)
                )
                if engine:
                    audio.writeframes(samples.ljust(length * 2000, b"\0"))
                start, end = round(frames * 1000 / FPS), round((frames + length) * 1000 / FPS)
                cues.append(
                    f"{len(cues) + 1}\n{_stamp(start)} --> {_stamp(end)}\n"
                    + textwrap.fill(script, 52)
                    + "\n"
                )
                shot = stage.shot(step, track, visible)
                if track:
                    track.update(
                        start_ms=start, end_ms=end, cutaway=bool(shot[4]), azimuth_rad=shot[3]
                    )
                shots.append((i, track, visible.copy(), shot, words, detail, kind, length))
                frames += length
    (work / "steps.srt").write_text("\n".join(cues), encoding="utf-8")
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1280x720",
        "-r",
        str(FPS),
        "-i",
        "-",
    ]
    if engine:
        args += ["-i", "voice.wav"]
    args += [
        "-i",
        "steps.srt",
        "-c:s",
        "mov_text",
        "-c:a",
        "aac",
        "-c:v",
        "libx264",
        "-crf",
        "17",
        "-preset",
        "veryfast",
        "-threads",
        "3",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "out.mp4",
    ]
    with subprocess.Popen(args, cwd=work, stdin=subprocess.PIPE) as proc:
        current = 0
        for i, track, visible, shot, words, detail, kind, length in shots:
            for frame in range(length):
                local = frame / (length - 1)
                p = ease((local - 0.14) / 0.65)
                if kind in {"screw", "bolt"}:
                    gap = 1 - track["engagement_m"] / track["travel_m"]
                    p = gap * ease(local / 0.22) + (1 - gap) * ease((local - 0.22) / 0.63)
                elif kind == "snap":
                    p = 0.91 * ease(local / 0.55) + 0.09 * ease((local - 0.59) / 0.075)
                elif kind == "press_fit":
                    p = 0.65 * ease(local / 0.34) + 0.35 * ease((local - 0.34) / 0.52)
                image = stage.render(shot, visible, track, p, local)
                tag = {
                    "review": "POSITION ONLY",
                    "inspect": "REVIEW",
                    "place": "MODELED APPROACH",
                }.get(kind, kind.upper().replace("_", " "))

                if kind in {"screw", "bolt"}:
                    remaining = (1 - p) * track["travel_m"]
                    n = max(0.0, (track["engagement_m"] - remaining) / track["pitch_m"])
                    tag = f"{kind.upper()}   /   {n:.2f} TURNS"
                if shot[4] and 0.2 < local < 0.9:
                    tag += " / CUTAWAY"
                stage.overlay(
                    image,
                    i + 1,
                    len(records),
                    words,
                    detail,
                    tag,
                    current / max(1, frames - 1),
                    preview,
                )
                proc.stdin.write(image.tobytes())
                current += 1
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Assembly video encoding failed")
    stage.ctx.release()
    return dict(
        motion="assembly_3d",
        chapters=chapters,
        duration_ms=round(frames * 1000 / FPS),
        narrated=bool(engine),
        plan=plan,
        physical_validation=False,
    )
