"""Render written and interactive tutorials from one verified trace."""

from __future__ import annotations

import hashlib
import html
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .video import render_video


def _canonical_hash(value: Any) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return hashlib.sha256(data).hexdigest()


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalise_trace(trace: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    records = list(trace)
    if not records:
        raise ValueError("tutorial generation requires a verified trace")
    failures = [record for record in records if record.get("status") != "pass"]
    if failures:
        raise ValueError("tutorial generation refuses a trace with failed operations")
    if records[-1].get("acceptance_test") is not True:
        raise ValueError(
            "tutorial generation requires the final trace record to invoke the acceptance test"
        )
    return records


def _markdown(records: list[dict[str, Any]], title: str, mode: str) -> str:
    lines = [
        f"# {title}",
        "",
        f"Mode: **{mode}**",
        "",
        "> Generated from a verified operation trace. Confirm all measurements and "
        "complete the final inspection before physical use.",
        "",
    ]
    for index, record in enumerate(records, start=1):
        name = str(record.get("description") or record["operation_id"].replace("_", " ").title())
        lines.extend([f"## {index}. {name}", ""])
        objects = ", ".join(record.get("objects", [])) or "See operation record"
        tools = ", ".join(record.get("tools", [])) or "No separate tool"
        state = record.get("after_hash", record.get("state_hash", "unknown"))
        lines.extend(
            [
                f"- Parts: {objects}",
                f"- Tools: {tools}",
                f"- Verified state: `{state}`",
            ]
        )
        if record.get("torque_nm") is not None:
            lines.append(f"- Torque: {record['torque_nm']} N m")
        checks = record.get("checks") or []
        if checks:
            lines.append("- Inspection: " + "; ".join(str(check) for check in checks))
        warning = record.get("warning")
        if warning:
            lines.append(f"- Warning: {warning}")
        lines.append("")
    lines.extend(
        [
            "## Final inspection",
            "",
            "- Run the scenario acceptance test recorded in the validation report.",
            "- Confirm the final checks listed above.",
            "- Record human review before using the build package.",
            "",
        ]
    )
    return "\n".join(lines)


def _interactive_html(
    records: list[dict[str, Any]], title: str, mode: str, video: dict[str, Any]
) -> str:
    times = [chapter["start_ms"] / 1000 for chapter in video.get("chapters", [])]
    player = ""
    if times:
        player = (
            f'<video controls preload="metadata" style="width:100%" src="{video["file"]}">'
            f'<a href="{video["file"]}">Download video</a></video>'
            f'<p><a href="{video["file"]}" download>Download MP4</a> · '
            f'<a href="{video["captions"]}" download>Download captions</a></p>'
        )
    safe_title = html.escape(title)
    payload = json.dumps(records, sort_keys=True, ensure_ascii=True).replace("</", "<\\/")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title}</title>
<style>
:root {{ color-scheme: light; font-family: system-ui, sans-serif; }}
body {{ max-width: 880px; margin: 2rem auto; padding: 0 1rem; color: #152c47; }}
#stage {{ border: 1px solid #9eb0c3; border-radius: 12px; padding: 1.25rem; background: #f4f7fa; }}
button {{ padding: .65rem 1rem; margin-right: .5rem; }}
code {{ overflow-wrap: anywhere; }}
</style>
</head>
<body>
<h1>{safe_title}</h1>
<p>Mode: <strong>{html.escape(mode)}</strong>. This replay is generated from the verified trace.</p>
{player}
<div id="stage">
  <h2 id="name"></h2>
  <p id="detail"></p><p><code id="state"></code></p>
  <button id="prev">Previous</button><button id="next">Next</button>
</div>
<script>
const trace = {payload};
let index = 0;
function render() {{
  const step = trace[index];
  document.getElementById("name").textContent =
    `${{index + 1}}. ${{step.description || step.operation_id}}`;
  document.getElementById("detail").textContent =
    `Tools: ${{(step.tools || []).join(", ") || "none"}} | ` +
    `Checks: ${{(step.checks || []).join("; ") || "recorded"}}`;
  document.getElementById("state").textContent =
    `Verified state: ${{step.after_hash || step.state_hash}}`;
  document.getElementById("prev").disabled = index === 0;
  document.getElementById("next").disabled = index === trace.length - 1;
}}
const movie = document.querySelector("video");
const starts = {json.dumps(times)};
function move(delta) {{
  index = Math.max(0, Math.min(trace.length - 1, index + delta));
  if (movie) movie.currentTime = starts[index];
  render();
}}
document.getElementById("prev").onclick = () => move(-1);
document.getElementById("next").onclick = () => move(1);
if (movie) movie.ontimeupdate = () => {{
  const current = starts.findLastIndex(start => start <= movie.currentTime);
  if (current >= 0 && current !== index) {{ index = current; render(); }}
}};
render();
</script>
</body>
</html>
"""


def render_tutorial(
    trace: Iterable[dict[str, Any]],
    output_dir: str | Path,
    *,
    title: str,
    mode: str = "beginner",
    scene_objects: list[dict[str, Any]] | None = None,
    motion: str | None = None,
) -> Path:
    """Write trace-derived guides, optional video and a lineage manifest."""

    if mode not in {"beginner", "expert", "repair", "robot"}:
        raise ValueError(f"unsupported tutorial mode: {mode}")
    records = _normalise_trace(trace)
    if motion is not None:
        from .screw_joint import trace as joint_trace

        if motion != "screw_joint" or records != joint_trace() or scene_objects:
            raise ValueError("Motion template does not match this assembly trace")
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    markdown_path = root / f"tutorial-{mode}.md"
    html_path = root / f"tutorial-{mode}.html"
    markdown_path.write_text(_markdown(records, title, mode), encoding="utf-8")
    video = render_video(records, scene_objects or [], title, root, mode, motion=motion)
    page = _interactive_html(records, title, mode, video)
    extras = {}
    if video["status"] == "rendered":
        extras = {video[key]: _file_hash(root / video[key]) for key in ("file", "captions")}
    html_path.write_text(page, encoding="utf-8")
    manifest = {
        "schema_version": "1.0",
        "renderer": "verified_trace_tutorial_v1",
        "video": video,
        "scene_sha256": _canonical_hash(scene_objects) if scene_objects else None,
        "mode": mode,
        "source_trace_sha256": _canonical_hash(records),
        "files": {
            markdown_path.name: _file_hash(markdown_path),
            html_path.name: _file_hash(html_path),
            **extras,
        },
        "validation": {
            "status": "pass",
            "all_operations_verified": True,
            "final_step_invokes_acceptance_test": (records[-1].get("acceptance_test") is True),
        },
        "human_review_status": "required",
        "limitations": [
            "Modeled screw joint only. No physical fit or torque test."
            if motion
            else "Modeled assembly paths only. Review marked positions and physical access."
            if video.get("motion") == "assembly_3d"
            else "Schematic replay only. Physical assembly requires human review."
        ],
    }
    manifest_path = root / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return root
