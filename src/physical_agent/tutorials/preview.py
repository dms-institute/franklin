"""Design review adapter. A mate graph is not an accepted physical build trace."""

from __future__ import annotations

import json
from pathlib import Path

from .renderer import _canonical_hash, _file_hash
from .video import render_video


def assembly_inputs(assembly):
    from ..hardware.sequence import plan_build
    from .motion import bounds, parts_from_scene

    sequence = plan_build(assembly)
    scene = assembly.scene()
    objects = scene["objects"]
    fasteners = {i.instance_id for i in assembly.instances if i.part.category == "fastener"}
    dependencies = {i.instance_id: set() for i in assembly.instances}
    for mate in assembly.tree_mates():
        dependencies[mate.child].add(mate.parent)
    for key, parents in assembly.parameter_records.get("build_after", {}).items():
        dependencies[key].update(parents)
    for obj in objects:
        if obj["instance_id"] in fasteners:
            obj["category"] = "fastener"
        obj["requires"] = sorted(dependencies[obj["instance_id"]])
    scene["repair_targets"] = assembly.parameter_records.get("repair_targets", [])
    parts = parts_from_scene(objects)
    boxes = {k: bounds(s.box for s in v) for k, v in parts.items()}
    blocked = {finding.instance_id for finding in sequence.blocked}
    declared = assembly.parameter_records.get("tutorial_motions", {})
    records = [dict(operation_id="overview", description="Assembly overview", objects=[])]
    for step in sequence.steps:
        # Within each independent wave, start low and defer hardware.
        ids = sorted(step.instances, key=lambda k: (k in fasteners, boxes[k][0, 2], k))
        for k in ids:
            name = k.replace("_", " ")
            motion = dict(declared.get(k, {}), object_id=k)
            if k in blocked:
                motion = {"object_id": k, "kind": "review", "reason": "Driver access blocked"}
            elif k in fasteners and motion.get("kind") not in {"screw", "bolt"}:
                motion = {"object_id": k, "kind": "review", "reason": "Thread motion unspecified"}
            records.append(
                dict(
                    operation_id=f"place_{k}",
                    description=name.capitalize(),
                    objects=[k],
                    motions=[motion],
                )
            )
    records.append(dict(operation_id="overview_end", description="Review the assembly", objects=[]))
    return scene, records, sequence.as_dict()


def render_assembly_preview(assembly, output_dir):
    scene, records, sequence = assembly_inputs(assembly)
    return write_preview(scene, records, sequence, output_dir)


def scene_steps(scene):
    """Sort a standalone world-space scene by dependencies, rejecting missing IDs."""
    from graphlib import TopologicalSorter

    if scene.get("length_unit", "m") != "m":
        raise ValueError("Convert scene dimensions to metres")
    items = {}
    for obj in scene["objects"]:
        key = obj.get("object_id") or obj["instance_id"]
        items.setdefault(key, obj)
    graph = {key: obj.get("requires", []) for key, obj in items.items()}
    if not graph or any(key not in graph for deps in graph.values() for key in deps):
        raise ValueError("Missing assembly component or dependency")
    records = [dict(operation_id="overview", description=scene["name"], objects=[])]
    for key in TopologicalSorter(graph).static_order():
        obj = items[key]
        motion = dict(obj.get("motion", {}), object_id=key)
        if "kind" not in motion and "fastener" in obj.get("category", ""):
            motion.update(kind="review", reason="Thread motion unspecified")
        records.append(
            dict(
                operation_id="place_" + key,
                description=obj.get("label") or key.replace("_", " "),
                objects=[key],
                motions=[motion],
            )
        )
    records.append(dict(operation_id="overview_end", description="Review the assembly", objects=[]))
    return records


def write_preview(scene, records, sequence, output_dir):
    objects = scene["objects"]
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    video = render_video(records, objects, scene["name"], root, "preview", preview=True)
    manifest = {
        "type": "design_preview",
        "physical_validation": False,
        "scene_sha256": _canonical_hash(objects),
        "sequence": sequence,
        "records": records,
        "video": video,
        "files": {
            video[k]: _file_hash(root / video[k]) for k in ("file", "captions") if k in video
        },
    }
    if video.get("plan"):
        from .service import assess

        manifest["service"] = assess(scene, scene.get("repair_targets", []), records)
        guide = root / "preview.md"
        guide.write_text(preview_guide(scene["name"], records, video["plan"]), encoding="utf-8")
        manifest["files"][guide.name] = _file_hash(guide)
    (root / "preview.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def preview_guide(title, records, plan):
    lines = [f"# {title}", "", "Design preview only. Physical assembly has not been validated.", ""]
    number = 0
    for record, step in zip(records, plan, strict=True):
        for track in step["tracks"]:
            number += 1
            kind = track["kind"]
            if kind == "review":
                detail = f"Final position only. {track['reason']}."
            elif kind == "wire":
                detail = f"Follow the modeled route through {len(track['path_m'])} points."
            else:
                axis = ", ".join(f"{x:g}" for x in track["axis"])
                detail = (
                    f"{kind.replace('_', ' ').capitalize()} from {track['travel_m'] * 1000:g} mm "
                    f"away along ({axis}) toward the installed position."
                )
                if kind in {"screw", "bolt"}:
                    turns = track["engagement_m"] / track["pitch_m"]
                    detail += (
                        f" The model shows {turns:g} turns at {track['pitch_m'] * 1000:g} mm pitch."
                    )
            lines.append(f"{number}. **{record['description']}** — {detail}")
    return "\n".join(lines) + "\n"
