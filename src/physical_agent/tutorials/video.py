"""Render local MP4 assembly reviews from Franklin assembly travelers."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from .renderer import _canonical_hash, _file_hash, _normalise_trace


def trace_for_video(traveler, scene, notes=None):
    """Validate integrity and scene coverage before opening an encoder."""
    digest = traveler.get("artifact_sha256")
    if not digest or digest != _canonical_hash(
        {k: v for k, v in traveler.items() if k != "artifact_sha256"}
    ):
        raise ValueError("Traveler digest mismatch")
    if (
        not traveler.get("passed")
        or not traveler.get("applicable")
        or traveler.get("assembly_id") != scene.get("assembly_id")
    ):
        raise ValueError("Require a passing traveler for this assembly")
    steps = traveler["work_instructions"]
    if not steps or [s["step"] for s in steps] != list(range(1, len(steps) + 1)):
        raise ValueError("Invalid traveler sequence")
    ids = [i for s in steps for i in s["instances"]]
    visible = {obj["instance_id"] for obj in scene["objects"]}
    if len(ids) != len(set(ids)) or not visible or visible - set(ids):
        raise ValueError("Duplicate or unsequenced geometry")
    notes = notes or {}
    if notes and notes.get("traveler") != digest:
        raise ValueError("Guide annotations belong to a different traveler")
    sequence_ok = any(
        f["code"] == "sequence_complete" and f["passed"] for f in traveler["findings"]
    )
    if not sequence_ok:
        raise ValueError("Missing sequence acceptance")
    records = []
    for s in steps:
        records.append(
            dict(
                operation_id=str(s["step"]),
                objects=s["instances"],
                description=s["title"],
                checks=s["inspections"],
                after_hash=_canonical_hash(s),
                status="pass",
                acceptance_test=s == steps[-1],
            )
        )
    return _normalise_trace(records)


def chapters(records, notes):
    """Each chapter references the source step. Deferred items appear only in a final preview."""
    pages = []
    deferred = set(notes.get("defer", []))
    ids = {i for r in records for i in r["objects"]}
    if not deferred <= ids:
        raise ValueError("Unknown deferred part")
    for record in records:
        num = record["operation_id"]
        available = set(record["objects"]) - deferred
        groups = notes.get("steps", {}).get(num) or [
            dict(
                title=record["description"],
                body=" · ".join(record["checks"][:2])
                or "Check fit and orientation before continuing.",
            )
        ]
        for group in groups:
            items = set(group.get("items", sorted(available)))
            if not items <= available:
                raise ValueError("Part outside current step")
            available -= items
            pages.append((num, group["title"], group["body"], sorted(items)))
        if available:
            raise ValueError("Incomplete annotated step")
    if deferred:
        pages.append(("END", notes["final_title"], notes["final_note"], sorted(deferred)))
    return pages


def device_inputs(path):
    from ..hardware.assembly import Assembly
    from ..hardware.device_package import read_device_package_contents

    package = read_device_package_contents(path)
    if not package["ok"]:
        raise ValueError("Device package validation failed")
    members = package["members"]
    if not {"shop-package/assembly.json", "manufacturing/traveler.json"} <= members.keys():
        raise ValueError("This package needs an assembly and a traveler")
    return Assembly.model_validate_json(members["shop-package/assembly.json"]), json.loads(
        members["manufacturing/traveler.json"]
    )


def render_video(assembly, traveler, target, notes=None):
    """Caller resolves output under its workspace allowlist before invoking this adapter."""
    from ..hardware.assembly_traveler import build_assembly_traveler

    try:
        import moderngl as gl
        import numpy as np
        from PIL import Image, ImageColor, ImageDraw, ImageFont
    except ImportError as exc:
        raise ValueError("Install requirements-video.txt") from exc
    if not shutil.which("ffmpeg"):
        raise ValueError("FFmpeg with libx264 required")
    target = Path(target)
    if target.suffix.lower() != ".mp4":
        raise ValueError("Use an MP4 output path")
    notes = notes or {}
    traveler = traveler or build_assembly_traveler(assembly).as_dict()
    scene = assembly.scene()
    records = trace_for_video(traveler, scene, notes)
    pages = chapters(records, notes)
    if len(pages) > 100:
        raise ValueError("Split this assembly into subassemblies first")
    visible = {o["instance_id"] for o in scene["objects"]}
    if set(i.instance_id for i in assembly.instances) != {i for r in records for i in r["objects"]}:
        raise ValueError("Incomplete instance coverage")
    missing = sorted({i for r in records for i in r["objects"]} - visible)
    try:
        ctx = gl.create_standalone_context(backend="egl")
    except Exception:
        ctx = gl.create_standalone_context()
    width, height = 816, 580
    fb = ctx.simple_framebuffer((width, height))
    fb.use()
    ctx.enable(gl.DEPTH_TEST)
    prog = ctx.program(
        vertex_shader="""#version 330
    in vec3 vertex; in vec3 normal; in vec3 paint; in float phase;
    uniform mat3 camera; uniform vec3 center; uniform float scale; uniform float step_id; uniform float lift;
    out vec3 rgb;
    void main(){
      float selected=1.-step(.4,abs(phase-step_id));
      vec3 v=camera*((vertex-center)*scale+vec3(0,0,selected*lift));
      gl_Position=vec4(v.x*0.71,v.y,-v.z*.18,1.);
      if(phase>step_id+.1) gl_Position=vec4(4.,4.,4.,1.);
      vec3 n=normalize(camera*normal);
      float light=.55+.45*abs(dot(n,normalize(vec3(-.45,.8,.65))));
      rgb=mix(paint,vec3(.02,.75,.63),selected*.65)*light+vec3(.055);
    }""",
        fragment_shader="""#version 330
    in vec3 rgb; out vec4 color;
    void main(){ color=vec4(rgb,1.); }""",
    )
    phase = {name: i for i, page in enumerate(pages) for name in page[3]}
    arrays = []
    for o in scene["objects"]:
        xyz = np.asarray(o["vertices"], dtype=float)[np.asarray(o["triangles"], dtype=int)]
        if not xyz.size:
            continue
        n = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        v = xyz.reshape(-1, 3)
        c = np.asarray(ImageColor.getrgb(o["color_hex"])[:3]) / 255.0
        arrays.append(
            np.column_stack(
                (
                    v,
                    np.repeat(n, 3, axis=0),
                    np.tile(c, (len(v), 1)),
                    np.full(len(v), phase[o["instance_id"]]),
                )
            )
        )
    mesh = np.vstack(arrays).astype("f4")
    if not np.isfinite(mesh).all():
        raise ValueError("Non-finite geometry")
    vao = ctx.vertex_array(
        prog, [(ctx.buffer(mesh.tobytes()), "3f 3f 3f 1f", "vertex", "normal", "paint", "phase")]
    )
    vertices = mesh[:, :3]
    center = (vertices.min(0) + vertices.max(0)) / 2
    radius = max(np.linalg.norm(vertices - center, axis=1).max(), 1e-7)
    prog["center"].value = tuple(center)
    prog["scale"].value = 1.02 / radius
    title = notes.get("title") or assembly.name or assembly.id

    def font(size, bold=False):
        return ImageFont.truetype("DejaVuSans" + ("-Bold" if bold else "") + ".ttf", size)

    def lines(draw, text, face, limit):
        words = text.split()
        row = ""
        for word in words:
            if draw.textlength(row + " " + word, font=face) > limit and row:
                yield row
                row = ""
            row = (row + " " + word).strip()
        if row:
            yield row

    def label(draw, x, y, message, size, bold=False, ink="#142d42", limit=374, count=5):
        while size > 13:
            f = font(size, bold)
            rows = list(lines(draw, message, f, limit))
            if len(rows) <= count and all(draw.textlength(r, font=f) <= limit for r in rows):
                break
            size -= 1
        for row in rows[:count]:
            draw.text((x, y), row, font=f, fill=ink)
            y += size + 8

    fps = 24
    seconds = 6
    frames = fps * seconds
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        mp4 = Path(temp) / "guide.mp4"
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            "1280x720",
            "-r",
            str(fps),
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(mp4),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as enc:
            for j, (num, heading, body, items) in enumerate(pages):
                canvas = Image.new("RGB", (1280, 720), "#eef2f5")
                d = ImageDraw.Draw(canvas)
                d.rectangle((0, 0, 1280, 87), fill="#10293c")
                label(d, 36, 25, "FRANKLIN    /    " + title, 27, True, "white", 900, 1)
                label(
                    d,
                    999,
                    30,
                    "ASSEMBLY   •   %02d / %02d" % (j + 1, len(pages)),
                    18,
                    True,
                    "#8ee3d3",
                    255,
                    1,
                )
                d.rounded_rectangle((834, 110, 1251, 657), radius=20, fill="white")
                label(
                    d,
                    862,
                    147,
                    "TRAVELER   /   " + num if num != "END" else "FINAL PREVIEW",
                    17,
                    True,
                    "#007668",
                )
                label(d, 862, 197, heading, 34, True, limit=355, count=3)
                label(d, 862, 341, body, 23, limit=355, count=8)
                label(
                    d,
                    862,
                    607,
                    f"{len(items)} listed  •  {len(set(items) & visible)} modeled",
                    17,
                    False,
                    "#526578",
                )
                label(
                    d,
                    36,
                    672,
                    notes.get(
                        "footer", "CAD sequence review   /   Confirm physical fit before use"
                    ),
                    18,
                    True,
                    "#334d65",
                    1190,
                    1,
                )
                prog["step_id"].value = float(j)
                for k in range(frames):
                    u = k / frames
                    t = (j + u) / len(pages)
                    ang = -1.0 + 2.7 * t
                    elev = 0.76 + 0.32 * math.sin(2 * math.pi * t)
                    eye = np.array(
                        [
                            math.cos(ang) * math.cos(elev),
                            math.sin(ang) * math.cos(elev),
                            math.sin(elev),
                        ]
                    )
                    right = np.array([-math.sin(ang), math.cos(ang), 0])
                    cam = np.stack([right, np.cross(eye, right), eye])
                    prog["camera"].write(cam.T.astype("f4").tobytes())
                    prog["lift"].value = 0.34 * (1 - min(1, u * 2.3)) ** 2
                    fb.clear(0.933, 0.949, 0.961, 1)
                    vao.render()
                    pic = Image.frombytes("RGB", (width, height), fb.read(components=3)).transpose(
                        Image.Transpose.FLIP_TOP_BOTTOM
                    )
                    canvas.paste(pic, (10, 88))
                    d.rectangle((0, 713, int(1280 * t), 720), fill="#029685")
                    enc.stdin.write(canvas.tobytes())
            enc.stdin.close()
            if enc.wait():
                raise ValueError("MP4 encoding failed")
        mp4.replace(target)
    ctx.release()
    manifest = dict(
        assembly=assembly.id,
        traveler_sha256=traveler["artifact_sha256"],
        scene_sha256=_canonical_hash(scene),
        annotations_sha256=_canonical_hash(notes),
        mp4_sha256=_file_hash(target),
        physical_validation=False,
        missing_geometry=missing,
        chapters=[
            dict(start_s=i * seconds, step=p[0], title=p[1], parts=p[3])
            for i, p in enumerate(pages)
        ],
    )
    target.with_suffix(".video.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


VIDEO_BUTTON = """<button id="exportVideo" type="button">Generate assembly video (MP4)</button>
<span id="videoState" role="status"></span>
<script>
const exportButton=document.getElementById('exportVideo');
exportButton.onclick=async ()=>{
 const status=document.getElementById('videoState');
 exportButton.disabled=true;
 status.textContent=' Rendering the current design locally…';
 try{
  const response=await fetch('/api/guide/video',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
  if(!response.ok)throw Error((await response.json()).error || 'Render failed');
  const link=document.createElement('a');
  link.href=URL.createObjectURL(await response.blob()); link.download='assembly-guide.mp4';
  link.click(); setTimeout(()=>URL.revokeObjectURL(link.href),60000);
  status.textContent=' Download ready. Review assembly fit before building.';
 }catch(error){status.textContent=error.message;}
 finally{exportButton.disabled=false;}
};
</script>"""


def studio_video(handler):
    """Export the live Studio assembly locally. Never accept client paths."""
    from urllib.parse import urlsplit

    from ..workflow import EngineeringWorkflow

    host = handler.headers.get("Host", "")
    origin = handler.headers.get("Origin", "")
    if (
        handler.client_address[0] not in {"127.0.0.1", "::1"}
        or urlsplit("//" + host).hostname not in {"127.0.0.1", "::1", "localhost"}
        or origin not in {"http://" + host, "https://" + host}
        or handler.headers.get_content_type() != "application/json"
    ):
        return handler._json({"error": "Video export requires local Studio."}, 403)
    try:
        assembly = handler.session.assembly.model_copy(deep=True)
        if not assembly.instances:
            raise ValueError("Open a populated design")
        workflow = EngineeringWorkflow(workspace_root=handler.workspace)
        folder = workflow._output("artifacts/assembly-videos")
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=folder) as job:
            path = Path(job) / "assembly-guide.mp4"
            render_video(assembly, None, path)
            data = path.read_bytes()
    except Exception as exc:
        return handler._json({"error": str(exc)}, 422)
    return handler._send_binary(data, kind="video/mp4", filename="assembly-guide.mp4")
