"""Offline, step-indexed assembly videos from accepted operation records."""

from __future__ import annotations

import itertools
import re
import shutil
import subprocess
import tempfile
import textwrap
import wave
from pathlib import Path
from typing import Any


def _sections(record: dict[str, Any], labels: dict[str, str]) -> list[tuple[str, str]]:
    action = record.get("description") or record["operation_id"]
    sections = [("Action", str(action))]
    if record.get("warning"):
        sections.insert(0, ("Warning", str(record["warning"])))
    for key, label in (("objects", "Parts"), ("tools", "Tools"), ("checks", "Check")):
        if record.get(key):
            values = [str(value) for value in record[key]]
            if key == "objects":
                values = [labels.get(value, value) for value in values]
            sections.extend((label, value) for value in values)
    if record.get("torque_nm") is not None:
        sections.append(("Torque", f"{record['torque_nm']} N m"))
    return sections


def _diagram(draw, objects, active, font):
    """Project the run's bounding boxes. Never infer assembly motion from order."""
    solids = []
    for item in objects:
        bounds = item.get("bounds", {})
        if not {"minimum_m", "maximum_m"} <= bounds.keys():
            continue
        corners = list(
            itertools.product(*zip(bounds["minimum_m"], bounds["maximum_m"], strict=False))
        )
        points = [(x + 0.55 * y, 0.26 * x - 0.47 * y - z) for x, y, z in corners]
        solids.append((item["object_id"] in active, sum(x - y + z for x, y, z in corners), points))
    if not solids:
        return
    xs, ys = zip(*(p for _, _, points in solids for p in points), strict=False)
    scale = min(500 / max(max(xs) - min(xs), 1e-6), 310 / max(max(ys) - min(ys), 1e-6))
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    for selected, _, points in sorted(solids):
        projected = [(950 + (x - cx) * scale, 380 + (y - cy) * scale) for x, y in points]
        colors = (
            ("#008879", "#005c56", "#44dac2") if selected else ("#92a6ba", "#71879e", "#d8e3ed")
        )
        for face, color in zip(((0, 4, 5, 1), (4, 6, 7, 5), (1, 5, 7, 3)), colors, strict=False):
            draw.polygon([projected[k] for k in face], fill=color, outline="#294258")
    label = (
        "Highlighted parts  /  schematic"
        if any(s[0] for s in solids)
        else "Assembly overview  /  schematic"
    )
    draw.text((950, 584), label, font=font, fill="#35566a", anchor="mm")


def _stamp(ms: int) -> str:
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def _speak(engine: str, text: str, path: Path) -> tuple[int, bytes]:
    subprocess.run(
        [engine, "-s", "155", "-w", str(path), "--stdin"],
        input=text.encode(),
        check=True,
        timeout=30,
        capture_output=True,
    )
    with wave.open(str(path)) as source:
        if source.getnchannels() != 1 or source.getsampwidth() != 2:
            raise ValueError("Expected mono 16-bit narration")
        return source.getframerate(), source.readframes(source.getnframes())


def _encode(records, objects, title, work, engine):
    from PIL import Image, ImageDraw, ImageFont

    def font(size, bold=False):
        for family in ("DejaVuSans", "LiberationSans", "Arial"):
            try:
                return ImageFont.truetype(family + ("-Bold" if bold else "") + ".ttf", size)
            except OSError:
                continue
        return ImageFont.load_default(size=size)

    small, medium, bold = font(21), font(24), font(32, True)
    cues, playlist, chapters = [], [], []
    elapsed = 0
    with wave.open(str(work / "voice.wav"), "wb") as audio:
        audio.setparams((1, 2, 22050, 0, "NONE", ""))
        for number, record in enumerate(records, 1):
            chapters.append({"operation_id": record["operation_id"], "start_ms": elapsed})
            labels = {item["object_id"]: item["label"] for item in objects if item.get("label")}
            sections = _sections(record, labels)
            rows = [
                (label if i == 0 else "", line)
                for label, value in sections
                for i, line in enumerate(
                    textwrap.wrap(
                        value, 29 if objects else 58, break_long_words=False, break_on_hyphens=False
                    )
                )
            ]
            for offset in range(0, len(rows), 9):
                image = Image.new("RGB", (1280, 720), "#f3f7fa")
                draw = ImageDraw.Draw(image)
                draw.rectangle((0, 0, 1280, 100), fill="#122f43")
                draw.text((50, 32), "FRANKLIN   /   BUILD", font=medium, fill="#64e4cc")
                draw.text(
                    (1225, 50),
                    textwrap.shorten(title, 48, placeholder="..."),
                    font=medium,
                    fill="white",
                    anchor="rm",
                )
                step = f"STEP {number:02}  /  {len(records):02}"
                if record.get("acceptance_test"):
                    step += "     FINAL CHECK"
                draw.text((50, 131), step, font=bold, fill="#006d62")
                page = rows[offset : offset + 9]
                for j, (label, line) in enumerate(page):
                    y = 207 + j * 46
                    color = "#ad4218" if label == "Warning" else "#006d62"
                    draw.text((50, y + 3), label.upper(), font=small, fill=color)
                    limit = 495 if objects else 1040
                    face = (
                        medium
                        if medium.getlength(line) <= limit
                        else font(max(1, int(24 * limit / medium.getlength(line))))
                    )
                    draw.text((177, y), line, font=face, fill="#122f43")
                draw.text(
                    (50, 658),
                    "ASSEMBLY RECORD    /    Human review required",
                    font=small,
                    fill="#415c70",
                )
                draw.rectangle((0, 708, 1280 * number / len(records), 720), fill="#008879")
                starts = [i for i, (label, _) in enumerate(page) if label or i == 0]
                for i, first in enumerate(starts):
                    last = starts[i + 1] if i + 1 < len(starts) else len(page)
                    label = page[first][0]
                    value = " ".join(line for _, line in page[first:last])
                    phrase = (label + ". " if label else "") + value
                    frame = image.copy()
                    overlay = ImageDraw.Draw(frame)
                    overlay.rounded_rectangle(
                        (29, 207 + 46 * first, 36, 191 + 46 * last), radius=3, fill="#008879"
                    )
                    if objects:
                        active = set(record.get("objects", []))
                        if label == "Parts":
                            active = {key for key in active if labels.get(key, key) == value}
                        _diagram(overlay, objects, active, small)
                    filename = f"scene-{len(cues)}.png"
                    frame.save(work / filename)
                    spoken = re.sub(r"(\d+)_(\d+)mm\b", r"\1.\2 millimeters", phrase)
                    spoken = spoken.replace("_", " ").replace(" N m", " newton metres")
                    spoken = spoken.replace("<=", " at most ").replace(">=", " at least ")
                    spoken = spoken.replace("==", " equals ")
                    samples = b""
                    if engine:
                        rate, samples = _speak(engine, spoken, work / "line.wav")
                        if rate != 22050:
                            raise ValueError("Unsupported speech rate")
                    seconds = max(2, len(phrase.split()) / 2.4, len(samples) / 44100 + 0.35)
                    duration = int(seconds * 10 + 1) * 100
                    if engine:
                        audio.writeframes(samples.ljust(duration * 44100 // 1000, b"\0"))
                    cues.append(
                        f"{len(cues) + 1}\n{_stamp(elapsed)} --> {_stamp(elapsed + duration)}\n"
                        + textwrap.fill(phrase, 54, break_long_words=False, break_on_hyphens=False)
                        + "\n"
                    )
                    elapsed += duration
                    playlist.append(f"file '{filename}'\nduration {duration / 1000:.3f}\n")
    (work / "steps.srt").write_text("\n".join(cues), encoding="utf-8")
    (work / "frames.txt").write_text("".join(playlist) + f"file '{filename}'\n", encoding="utf-8")
    args = ["ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-i", "frames.txt"]
    if engine:
        args += ["-i", "voice.wav"]
    args += ["-i", "steps.srt", "-c:s", "mov_text", "-c:a", "aac"]
    args += [
        "-vf",
        "fps=10",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-t",
        str(elapsed / 1000),
        "-movflags",
        "+faststart",
        "out.mp4",
    ]
    subprocess.run(args, cwd=work, capture_output=True, timeout=300, check=True)
    return chapters, elapsed


def render_video(records, objects, title, root, mode, *, motion=None, preview=False):
    """Keep written guides usable on machines without optional local renderers."""
    movie = root / f"tutorial-{mode}.mp4"
    captions = movie.with_suffix(".srt")
    engine = (
        shutil.which("espeak-ng") or shutil.which("espeak") or shutil.which("franklin-espeak-ng")
    )
    with tempfile.TemporaryDirectory(dir=root) as temp:
        work = Path(temp)
        if not shutil.which("ffmpeg"):
            movie.unlink(missing_ok=True)
            captions.unlink(missing_ok=True)
            return {"status": "unavailable", "reason": "FFmpeg is not installed"}
        if motion == "screw_joint":
            from .screw_joint import encode

            chapters, elapsed, narrated = encode(work)
            (work / "out.mp4").replace(movie)
            (work / "steps.srt").replace(captions)
            return {
                "status": "rendered",
                "motion": motion,
                "file": movie.name,
                "captions": captions.name,
                "narrated": narrated,
                "duration_ms": elapsed,
                "chapters": chapters,
            }
        fallback = {}
        if objects and all(obj.get("display") or "vertices" in obj for obj in objects):
            try:
                from .assembly_video import encode as encode_assembly

                details = encode_assembly(records, objects, work, engine, preview)
                (work / "out.mp4").replace(movie)
                (work / "steps.srt").replace(captions)
                return {
                    "status": "rendered",
                    "file": movie.name,
                    "captions": captions.name,
                    **details,
                }
            except (ImportError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                fallback = {"fallback_reason": str(error)}
                (work / "out.mp4").unlink(missing_ok=True)
        if preview:
            movie.unlink(missing_ok=True)
            captions.unlink(missing_ok=True)
            return {
                "status": "unavailable",
                "reason": fallback.get("fallback_reason", "No mesh geometry"),
            }
        for voice in [engine, None] if engine else [None]:
            try:
                chapters, elapsed = _encode(records, objects, title, work, voice)
                (work / "out.mp4").replace(movie)
                (work / "steps.srt").replace(captions)
                return {
                    "status": "rendered",
                    "file": movie.name,
                    "captions": captions.name,
                    "narrated": bool(voice),
                    "motion": "schematic",
                    **fallback,
                    "duration_ms": elapsed,
                    "chapters": chapters,
                }
            except (
                ImportError,
                OSError,
                subprocess.SubprocessError,
                wave.Error,
                ValueError,
            ) as error:
                reason = str(error)
                (work / "out.mp4").unlink(missing_ok=True)
    movie.unlink(missing_ok=True)
    captions.unlink(missing_ok=True)
    return {"status": "unavailable", "reason": reason}
