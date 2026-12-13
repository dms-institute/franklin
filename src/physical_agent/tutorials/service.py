"""Compare modeled assembly effort and reversible access. No acceptance claims."""

from itertools import pairwise
from math import isfinite

import numpy as np

from .motion import _track, bounds, compile_plan, parts_from_scene, sweep_clear, unit
from .preview import scene_steps
from .renderer import _canonical_hash


def _access(spec, parts, others):
    """Conservative swept tool or hand envelope starting at the contact point."""
    data = spec.get("access")
    if data is None:
        return []
    start = np.asarray(data["start_m"], float)
    radius, reach = float(data["radius_m"]), float(data["reach_m"])
    if (
        start.shape != (3,)
        or not np.isfinite(start).all()
        or not all(isfinite(x) and x > 0 for x in (radius, reach))
    ):
        raise ValueError("Invalid access envelope")
    axis = unit(data["axis"])
    pad = radius * np.sqrt(np.maximum(0, 1 - axis**2))
    box = np.array([start - pad, start + pad])
    return [
        key
        for key in others
        if not sweep_clear(
            box,
            axis * reach,
            np.array([b for solid in parts[key] for b in solid.collision_boxes()]),
        )
    ]


def _repair(target, specs, parts, children, scale):
    """Remove dependents first, then obstacles on the chosen extraction axis."""
    remaining = set(parts)
    removed = []
    pending = [target]
    reasons = {}
    issue = None
    while pending:
        key = pending[-1]
        spec = specs[key]
        kind = spec.get("kind", "place")
        if spec.get("reversible") is False or (
            kind in {"snap", "press_fit"} and spec.get("reversible") is not True
        ):
            issue = f"{key} needs a confirmed release method"
            break
        if kind in {"wire", "review"}:
            issue = f"{key} requires review: " + spec.get("reason", "disconnect path missing")
            break
        blockers = sorted(children[key] & remaining)
        reason = "dependency"
        if not blockers:
            others = sorted(remaining - {key})
            blockers = _access(spec, parts, others)
            reason = "tool or hand access"
        if not blockers:
            # Require a full exit, even when the animation starts near the seat.
            motion = dict(spec, travel_m=max(float(spec.get("travel_m", 0)), scale * 1.01))
            track = _track(motion, parts, others, scale)
            if track["kind"] != "review":
                removed.append(key)
                remaining.remove(key)
                pending.pop()
                continue
            free = _track(motion, parts, [], scale)
            if free["kind"] == "review":
                issue = f"{key}: {free['reason']}"
                break
            # Follow the declared axis or the default placement direction.
            motion["axis"] = free["axis"]
            blockers = [k for k in others if _track(motion, parts, [k], scale)["kind"] == "review"]
            reason = "extraction path"
        if not blockers or any(b in pending for b in blockers):
            issue = f"{key} has unresolved interference with {', '.join(blockers)}"
            break
        blocker = blockers[0]
        reasons[blocker] = dict(blocks=key, reason=reason)
        pending.append(blocker)
    return dict(
        target=target,
        removal_order=removed,
        blockers=reasons,
        extra_parts=len(removed) - 1 if not issue else None,
        reassembly_order=removed[::-1] if not issue else [],
        review=issue,
    )


def assess(scene, targets, records=None):
    """Estimate operations for one design, retaining missing data and review flags."""
    if isinstance(targets, str) or len(set(targets)) != len(targets):
        raise ValueError("Provide unique repair targets as a list")
    if records is None:
        records = scene_steps(scene)
    parts = parts_from_scene(scene["objects"])
    plan = compile_plan(records, parts)
    specs = {m["object_id"]: m for r in records for m in r.get("motions", [])}
    if set(specs) != set(parts) or set(targets) - set(parts):
        raise ValueError("Every part needs a motion record and each repair target must exist")
    children = {k: set() for k in parts}
    for obj in scene["objects"]:
        key = obj.get("object_id") or obj["instance_id"]
        for parent in obj.get("requires", []):
            children[parent].add(key)
    extent = bounds(s.box for group in parts.values() for s in group)
    scale = float(np.linalg.norm(extent[1] - extent[0]))
    tracks = [t for step in plan for t in step["tracks"]]
    reviews = {t["object_id"]: t["reason"] for t in tracks if t["kind"] == "review"}
    hardware = {
        obj.get("object_id") or obj.get("instance_id")
        for obj in scene["objects"]
        if "fastener" in obj.get("category", "")
    }
    fasteners = [k for k, m in specs.items() if k in hardware or m.get("kind") in {"bolt", "screw"}]
    installed = []
    for key, spec in specs.items():
        blocked = _access(spec, parts, installed)
        if blocked:
            reviews[key] = "Access blocked by " + ", ".join(blocked)
        installed.append(key)
    tools = [m["tool"] for m in specs.values() if m.get("tool")]
    missing = [k for k in fasteners if not specs[k].get("tool")]
    axes = [t["axis"] for t in tracks if "axis" in t and t["kind"] != "wire"]

    def changes(values):
        return sum(a != b for a, b in pairwise(values))

    build = dict(
        parts=len(parts),
        fasteners=len(fasteners),
        tools=tools,
        missing_tools=missing,
        unmodeled_access=[k for k, m in specs.items() if m.get("access") is None],
        tool_changes=changes(tools),
        approach_changes=changes(axes),
        review=reviews,
    )
    repairs = [_repair(k, specs, parts, children, scale) for k in targets]
    suggestions = [f"Resolve {k}: {v}" for k, v in reviews.items()]
    if changes(tools):
        suggestions.append("Group compatible operations or standardize drivers.")
    if changes(axes):
        suggestions.append("Check whether interfaces can share an approach direction.")
    for r in repairs:
        if r["review"]:
            suggestions.append(r["review"])
        elif r["extra_parts"]:
            obstacles = ", ".join(r["removal_order"][:-1])
            suggestions.append(f"Try independent access to {r['target']} past {obstacles}.")
    return dict(
        name=scene.get("name"),
        input_sha256=_canonical_hash([scene, records, targets]),
        physical_validation=False,
        build=build,
        repairs=repairs,
        suggestions=suggestions,
    )


def optimize(candidates, targets, *, repair_weight=1.0, eligible=None):
    """Compare equivalent revisions, keeping externally rejected variants out."""
    reports = {k: assess(scene, targets) for k, scene in candidates.items()}
    return rank_reports(reports, repair_weight=repair_weight, eligible=eligible)


def rank_reports(reports, *, repair_weight=1.0, eligible=None):
    """Rank only comparable target sets. Effort is an estimate, not time."""
    targets = [[r["target"] for r in report["repairs"]] for report in reports.values()]
    if not targets or not targets[0] or any(t != targets[0] for t in targets):
        raise ValueError("Compare the same repair targets across revisions")
    if not isfinite(repair_weight) or repair_weight < 0:
        raise ValueError("Provide candidates, repair targets and a finite nonnegative weight")
    results = {}
    for name, report in reports.items():
        b = report["build"]
        rejected = eligible is not None and eligible.get(name) is not True
        unresolved = bool(
            b["review"] or b["missing_tools"] or any(r["review"] for r in report["repairs"])
        )
        cost = b["parts"] + b["fasteners"] + b["tool_changes"] + b["approach_changes"]
        if not unresolved:
            cost += repair_weight * sum(2 * r["extra_parts"] for r in report["repairs"])
        results[name] = dict(
            report, excluded=rejected, effort=None if rejected or unresolved else cost
        )
    ranked = sorted(
        (k for k, v in results.items() if v["effort"] is not None),
        key=lambda k: (results[k]["effort"], k),
    )
    return dict(
        preferred=ranked[0] if ranked else None,
        ranking=ranked,
        candidates=results,
        repair_weight=repair_weight,
        physical_validation=False,
    )


def search_mounts(scene, members, offsets_m, targets, *, repair_weight=1.0, check=None):
    """Translate a rigid group to each allowed offset from its original location."""
    from copy import deepcopy

    if not members or not set(members) <= set(parts_from_scene(scene["objects"])):
        raise ValueError("Specify existing movable parts")
    candidates = {"baseline": scene}
    offsets = {"baseline": [0, 0, 0]}
    for i, raw in enumerate(offsets_m):
        offset = np.asarray(raw, float)
        if offset.shape != (3,) or not np.isfinite(offset).all():
            raise ValueError("Invalid mount offset in metres")
        candidate = deepcopy(scene)
        candidate.pop("bounds_m", None)
        for obj in candidate["objects"]:
            if (obj.get("object_id") or obj["instance_id"]) not in members:
                continue
            for solid in obj.get("display") or [obj]:
                field = "vertices" if "vertices" in solid else "center_m"
                solid[field] = (np.asarray(solid[field]) + offset).tolist()
            motion = obj.get("motion", {})
            if motion.get("access"):
                envelope = motion["access"]
                envelope["start_m"] = (np.asarray(envelope["start_m"]) + offset).tolist()
            for field in ("pivot_m", "path_m"):
                if field in motion:
                    motion[field] = (np.asarray(motion[field]) + offset).tolist()
        name = f"mount_{i}"
        candidates[name] = candidate
        offsets[name] = offset.tolist()
    eligible = {k: check(v) for k, v in candidates.items()} if check else None
    result = optimize(candidates, targets, repair_weight=repair_weight, eligible=eligible)
    result.update(
        offsets_m=offsets,
        members=members,
        external_check=check is not None,
        proposed_scene=candidates.get(result["preferred"]),
    )
    return result


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("targets", nargs="+")
    parser.add_argument("--move", action="append", default=[])
    parser.add_argument("--offset", type=float, nargs=3, action="append", default=[])
    parser.add_argument("--repair-weight", type=float, default=1.0)
    args = parser.parse_args()
    scene = json.loads(args.scene.read_text())
    if args.move or args.offset:
        result = search_mounts(
            scene, args.move, args.offset, args.targets, repair_weight=args.repair_weight
        )
    else:
        result = assess(scene, args.targets)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
