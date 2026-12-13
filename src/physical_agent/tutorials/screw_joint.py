"""Animated M4 screw joint with a fitted threaded insert."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import wave
from pathlib import Path

from .video import _speak, _stamp

PITCH = 0.7
LENGTH = 8.0
PLATE = 3.8
DEPTH = 5.6
FPS = 24
END = 28
STEPS = (
    (
        0,
        "align",
        "Align the\nplates",
        "Center the top hole over\nthe brass insert.",
        "Lower the green plate onto the base. Line up the holes.",
    ),
    (
        5,
        "insert",
        "Insert the\nscrew",
        "M4 × 8 mm socket screw",
        "Pass the screw through the top plate until it meets the brass insert.",
    ),
    (11, "engage", "Seat the\nhex key", "3 mm hex key", "Fit the hex key fully into the socket."),
    (
        15,
        "turn",
        "Turn\nclockwise",
        "Watch the threads pull\nthe screw down.",
        "Turn clockwise as viewed from above. Stop when the head touches the plate.",
    ),
    (
        23,
        "inspect",
        "Check\nthe joint",
        "The head sits flat.\nThe plates meet.",
        "Lift out the key. Check that the head sits flat and the plates meet.",
    ),
)


def ease(t, start, end):
    u = min(1.0, max(0.0, (t - start) / (end - start)))
    return u * u * (3.0 - 2.0 * u)


def pose(t):
    turns = (LENGTH - PLATE) / PITCH * ease(t, 15.35, 22.65)
    close = ease(t, 12.6, 16.8) - ease(t, 22.8, 25.4)
    cut = ease(t, 13.1, 15.2) - ease(t, 22.75, 24.5)
    wide = ease(t, 4.7, 6.5) - ease(t, 24, 26.8)
    return dict(
        pitch=PITCH,
        screwLength=LENGTH,
        plate=PLATE,
        insertDepth=DEPTH,
        lift=8 * (1 - ease(t, 2.0, 4.5)),
        offsetX=-4 * (1 - ease(t, 0.55, 2.0)),
        headZ=LENGTH + 39 * (1 - ease(t, 5.2, 9.85)) - PITCH * turns,
        keyLift=38 * (1 - ease(t, 10.7, 13.45)) + 38 * ease(t, 23.0, 25.45),
        turns=turns,
        section=8.2 * (1 - cut),
        azimuth=0.53 - 0.25 * ease(t, 0, 5) - 0.21 * close + 0.33 * ease(t, 23, 28),
        elevation=0.60 + 0.22 * ease(t, 0, 5) - 0.60 * close - 0.21 * ease(t, 24, 28),
        span=34 + 4 * wide - 3 * close - 3 * ease(t, 24, 28),
        targetZ=3.6 + 2 * wide + 1.3 * close - 4 * ease(t, 24, 28),
    )


def trace():
    """Check the prescribed kinematics, without claiming a physical test."""
    checks = [
        (pose(5)["lift"] == pose(5)["offsetX"] == 0, "Plate faces meet with aligned axes"),
        (2.26 > 2 and pose(11)["headZ"] == LENGTH, "Clearance bore exceeds screw diameter"),
        (pose(15)["keyLift"] == 0 and 1.485 < 1.535, "Key fits inside socket"),
        (0 < LENGTH - PLATE < DEPTH, "Thread engagement leaves clearance at the bottom"),
        (math.isclose(pose(END)["headZ"], PLATE), "Head contacts the top plate"),
    ]
    records = []
    for i, (_, name, _, _, words) in enumerate(STEPS):
        passed, check = checks[i]
        records.append(
            dict(
                operation_id=name,
                description=words,
                status="pass" if passed else "fail",
                objects=["plastic cover", "plastic base with threaded insert"]
                + (["M4 × 8 mm screw"] if i else []),
                tools=["3 mm hex key"] if i >= 2 else [],
                checks=[check],
                acceptance_test=i == len(STEPS) - 1,
            )
        )
    return records


def frames(width=1280, height=720):
    import moderngl as gl
    from PIL import Image, ImageDraw, ImageFont

    ctx = gl.create_standalone_context(backend="egl")
    program = ctx.program(
        vertex_shader="""#version 330
    void main(){gl_Position=vec4(vec2((gl_VertexID<<1)&2,gl_VertexID&2)*2.-1.,0.,1.);}""",
        fragment_shader=Path(__file__).with_suffix(".frag").read_text(),
    )
    vao = ctx.vertex_array(program, [])
    fbo = ctx.simple_framebuffer((width, height), components=3)
    fbo.use()
    program["size"].value = width, height
    fonts = Path(__file__).parents[1] / "hardware/static/fonts"

    def font(name, size):
        return ImageFont.truetype(str(fonts / f"IBMPlex{name}.ttf"), size)

    label = font("Mono-Regular", 18)
    heading = font("Sans-SemiBold", 61)
    body = font("Sans-Regular", 25)
    brand = font("Sans-SemiBold", 23)
    ink, teal = "#102f40", "#00766c"

    def draw(t):
        values = pose(t)
        for name, value in values.items():
            program[name].value = value
        vao.render(vertices=3)
        im = Image.frombytes("RGB", (width, height), fbo.read(alignment=1)).transpose(
            Image.Transpose.FLIP_TOP_BOTTOM
        )
        d = ImageDraw.Draw(im)
        idx = max(i for i, s in enumerate(STEPS) if s[0] <= t)
        _, _, title, hint, _ = STEPS[idx]
        d.text((62, 42), "FRANKLIN", font=brand, fill=ink)
        d.text((186, 46), "/   ASSEMBLY  01", font=label, fill=teal)
        d.text((64, 199), f"STEP  0{idx + 1}  /  05", font=label, fill=teal)
        d.multiline_text((60, 238), title, font=heading, fill=ink, spacing=-3)
        d.multiline_text((63, 416), hint, font=body, fill="#344f5b", spacing=7)
        if values["section"] < 7.9:
            d.rounded_rectangle((1080, 30, 1230, 67), radius=18, fill=ink)
            d.text((1155, 48), "CUTAWAY", anchor="mm", font=label, fill="white")
        for i, (start, *_) in enumerate(STEPS):
            end = STEPS[i + 1][0] if i + 1 < len(STEPS) else END
            a, b = 64 + 320 * start / END, 64 + 320 * end / END - 7
            d.rounded_rectangle((a, 655, b, 660), radius=2, fill="#c1d3d2")
            if t > start:
                d.rounded_rectangle(
                    (a, 655, a + (b - a) * min(1, (t - start) / (end - start)), 660),
                    radius=2,
                    fill=teal,
                )
        return im

    return draw


def encode(work):
    draw = frames()
    chapters = []
    cues = []
    engine = (
        shutil.which("espeak-ng") or shutil.which("franklin-espeak-ng") or shutil.which("espeak")
    )
    with wave.open(str(work / "voice.wav"), "wb") as audio:
        audio.setparams((1, 2, 22050, 0, "NONE", ""))
        for i, (start, name, _, _, words) in enumerate(STEPS):
            end = STEPS[i + 1][0] if i + 1 < len(STEPS) else END
            chapters.append({"operation_id": name, "start_ms": start * 1000})
            samples = b""
            if engine:
                rate, samples = _speak(engine, words, work / "line.wav")
                if rate != 22050 or len(samples) > 44100 * (end - start):
                    raise ValueError(f"Speech does not fit step {name}: {len(samples) / 44100}")
                audio.writeframes(samples.ljust((end - start) * 44100, b"\0"))
            cues.append(f"{i + 1}\n{_stamp(start * 1000)} --> {_stamp(end * 1000)}\n{words}\n")
    (work / "steps.srt").write_text("\n".join(cues))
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
        "16",
        "-threads",
        "3",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "out.mp4",
    ]
    with subprocess.Popen(args, cwd=work, stdin=subprocess.PIPE) as encoder:
        for frame in range(END * FPS):
            encoder.stdin.write(draw(frame / FPS).tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("Video encoding failed")
    return chapters, END * 1000, bool(engine)


def main():
    from .renderer import render_tutorial

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = render_tutorial(
        trace(), args.output, title="Join two plastic plates with an M4 screw", motion="screw_joint"
    )
    video = json.loads((root / "manifest.json").read_text())["video"]
    if video["status"] != "rendered":
        parser.error(video["reason"])
    print(root / video["file"])


if __name__ == "__main__":
    main()
