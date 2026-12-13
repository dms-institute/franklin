"""Compile ordered operations and world-space geometry into reviewable motion tracks.

Distances are metres. A positive approach axis points from the installed pose
towards the starting pose. Contact is allowed, volumetric overlap is not.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import pi

import numpy as np


@dataclass
class Solid:
    vertices: np.ndarray
    triangles: np.ndarray
    color: str
    segments: np.ndarray | None = None

    def collision_boxes(self):
        return [self.box] if self.segments is None else self.segments

    @property
    def box(self):
        return np.array([self.vertices.min(0), self.vertices.max(0)])


def unit(v):
    v = np.asarray(v, float)
    if v.shape != (3,) or not np.isfinite(v).all() or np.linalg.norm(v) < 1e-12:
        raise ValueError("Expected a finite nonzero direction")
    return v / np.linalg.norm(v)


def basis(axis):
    z = unit(axis)
    x = unit(np.cross(np.eye(3)[np.argmin(abs(z))], z))
    return np.array([x, np.cross(z, x), z])


def geometry(item, default="#628593"):
    segments = None
    color = item.get("color_hex", default)
    if "vertices" in item:
        v = np.asarray(item["vertices"], float)
        f = np.asarray(item["triangles"], int)
    else:
        center = np.asarray(item["center_m"], float)
        if item["primitive"] == "box":
            size = np.asarray(item["size_m"], float)
            if size.shape != (3,) or np.any(size <= 0):
                raise ValueError("Invalid box")
            v = center + size * (np.array(list(np.ndindex(2, 2, 2))) - 0.5)
            f = np.array(
                [
                    tri
                    for a, b, c, d in [
                        (0, 1, 3, 2),
                        (4, 6, 7, 5),
                        (0, 4, 5, 1),
                        (2, 3, 7, 6),
                        (0, 2, 6, 4),
                        (1, 5, 7, 3),
                    ]
                    for tri in [(a, b, c), (a, c, d)]
                ]
            )
        elif item["primitive"] in {"cylinder", "tube"}:
            n = 48
            r, h = item["radius_m"], item["length_m"]
            if min(r, h) <= 0:
                raise ValueError("Invalid cylinder")
            theta = np.arange(n) * 2 * pi / n
            ring = np.column_stack((r * np.cos(theta), r * np.sin(theta), np.full(n, h / 2)))
            v = center + np.vstack((ring, ring * [1, 1, -1])) @ basis(item.get("axis", [0, 0, 1]))
            f = []
            hollow = item["primitive"] == "tube"
            if hollow:
                inner = item["inner_radius_m"]
                if not 0 < inner < r:
                    raise ValueError("Invalid bore radius")
                ring[:, :2] *= inner / r
                v = np.vstack(
                    (
                        v,
                        center
                        + np.vstack((ring, ring * [1, 1, -1])) @ basis(item.get("axis", [0, 0, 1])),
                    )
                )
                segments = []
            for i in range(n):
                j = (i + 1) % n
                f.extend([(i, i + n, j), (j, i + n, j + n)])
                if hollow:
                    a, b, c, d = i + 2 * n, j + 2 * n, i + 3 * n, j + 3 * n
                    f.extend(
                        [
                            (a, b, c),
                            (b, d, c),
                            (i, j, a),
                            (j, b, a),
                            (i + n, c, j + n),
                            (j + n, c, d),
                        ]
                    )
                    sector = v[[i, j, i + n, j + n, a, b, c, d]]
                    segments.append([sector.min(0), sector.max(0)])
                elif 0 < i < n - 1:
                    f.extend([(0, i, j), (n, n + j, n + i)])
            f = np.array(f)
        else:
            raise ValueError("Unsupported display primitive")
    if (
        v.ndim != 2
        or v.shape[1] != 3
        or not np.isfinite(v).all()
        or f.ndim != 2
        or f.shape[1] != 3
        or not f.size
        or f.min() < 0
        or f.max() >= len(v)
    ):
        raise ValueError("Invalid tutorial mesh")
    return Solid(v, f, color, None if segments is None else np.array(segments))


def parts_from_scene(objects):
    parts = {}
    for obj in objects:
        name = obj.get("object_id") or obj.get("instance_id")
        if not name:
            raise ValueError("Missing scene ID")
        for item in obj.get("display") or [obj]:
            parts.setdefault(name, []).append(geometry(item, obj.get("color_hex", "#628593")))
    return parts


def bounds(boxes):
    arr = np.array(list(boxes))
    return np.array([arr[:, 0].min(0), arr[:, 1].max(0)])


def sweep_clear(box, offset, others):
    """Slab test over the entire translation, including both endpoints."""
    if len(others) == 0:
        return True
    lo = others[:, 0] - box[1] + 1e-9
    hi = others[:, 1] - box[0] - 1e-9
    still = np.abs(offset) < 1e-12
    overlap = np.all(~still | ((lo < 0) & (hi > 0)), axis=1)
    a, b = lo / np.where(still, 1, offset), hi / np.where(still, 1, offset)
    enter = np.where(still, -np.inf, np.minimum(a, b)).max(1)
    leave = np.where(still, np.inf, np.maximum(a, b)).min(1)
    return not np.any(overlap & (np.maximum(enter, 0) < np.minimum(leave, 1)))


def rotation(axis, angle):
    x, y, z = axis
    cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(angle) * cross + (1 - np.cos(angle)) * (cross @ cross)


def transform(track, progress):
    """Return rigid transform relative to the supplied final mesh."""
    axis = np.asarray(track["axis"])
    remaining = (1 - progress) * track["travel_m"]
    engage = track.get("engagement_m", 0)
    angle = 2 * pi * min(remaining, engage) / track.get("pitch_m", 1)
    rot = rotation(axis, angle)
    pivot = np.asarray(track["pivot_m"])
    return rot, axis * remaining + pivot - rot @ pivot


def _track(spec, parts, placed, scale):
    key = spec["object_id"]
    solids = parts[key]
    boxes = [b for s in solids for b in s.collision_boxes()]
    box = bounds(boxes)
    kind = spec.get("kind", "place")
    if kind == "review":
        return dict(object_id=key, kind="review", reason=spec.get("reason", "No declared path"))
    if kind not in {"place", "insert", "slide", "press_fit", "snap", "screw", "bolt", "wire"}:
        raise ValueError(f"Unknown assembly motion {kind}")
    pivot = np.asarray(spec.get("pivot_m", box.mean(0)), float)
    if pivot.shape != (3,) or not np.isfinite(pivot).all():
        raise ValueError("Invalid pivot")
    distance = float(
        spec.get("travel_m", max(0.22 * scale, 0.65 * np.linalg.norm(box[1] - box[0])))
    )
    if not np.isfinite(distance) or distance <= 0:
        raise ValueError("Invalid approach distance")
    track = dict(object_id=key, kind=kind, pivot_m=pivot.tolist(), travel_m=distance)
    obstacles = np.array([b for k in placed for s in parts[k] for b in s.collision_boxes()])
    if kind == "wire":
        if "path_m" not in spec:
            return dict(track, kind="review", reason="No wire route supplied")
        path = np.asarray(spec["path_m"], float)
        radius = float(spec["radius_m"])
        if (
            path.ndim != 2
            or path.shape[1] != 3
            or len(path) < 2
            or not np.isfinite(path).all()
            or not np.isfinite(radius)
            or radius <= 0
            or np.any(np.linalg.norm(np.diff(path, axis=0), axis=1) == 0)
        ):
            raise ValueError("Invalid wire route")
        if any(
            not sweep_clear(np.array([p - radius, p + radius]), q - p, obstacles)
            for p, q in zip(path[:-1], path[1:], strict=True)
        ):
            return dict(track, kind="review", reason="Wire clearance unresolved")
        # Future sweeps must see the entire installed cable, not its placeholder.
        parts[key] = [
            geometry(
                dict(
                    primitive="cylinder",
                    center_m=(a + b) / 2,
                    axis=b - a,
                    length_m=np.linalg.norm(b - a),
                    radius_m=radius,
                    color_hex="#e37632",
                )
            )
            for a, b in zip(path[:-1], path[1:], strict=True)
        ]
        return dict(track, path_m=path.tolist(), radius_m=radius, axis=[0, 0, 1])
    if "axis" not in spec and kind != "place":
        return dict(track, kind="review", reason="No approach axis supplied")
    directions = (
        [unit(spec["axis"])]
        if "axis" in spec
        else [
            np.array(a, float)
            for a in [(0, 0, 1), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, 0, -1)]
        ]
    )
    if kind in {"screw", "bolt"}:
        pitch = spec.get("pitch_m", 0)
        engage = spec.get("engagement_m", 0)
        if not (0 < pitch <= distance and 0 < engage <= distance and "pivot_m" in spec):
            return dict(track, kind="review", reason="Thread geometry missing")
        track.update(pitch_m=pitch, engagement_m=engage)
        # Bound every rotation of each solid about the fastener centreline.
        axis = directions[0]
        boxes = []
        for solid in solids:
            relative = solid.vertices - pivot
            heights = relative @ axis
            radius = np.linalg.norm(relative - heights[:, None] * axis, axis=1).max()
            ends = pivot + np.outer([heights.min(), heights.max()], axis)
            pad = radius * np.sqrt(np.maximum(0, 1 - axis**2))
            boxes.append(np.array([ends.min(0) - pad, ends.max(0) + pad]))
    if len(directions) > 1 and placed:
        installed = bounds(s.box for key0 in placed for s in parts[key0])
        outward = box.mean(0) - installed.mean(0)
        directions.sort(key=lambda d: -float(d @ outward))
    for axis in directions:
        if all(sweep_clear(b, axis * distance, obstacles) for b in boxes):
            return dict(track, axis=axis.tolist())
    return dict(track, kind="review", reason="No clear approach through modeled bounds")


def compile_plan(records, parts, objects=()):
    """Respect trace order. Review-only steps never invent an insertion path."""
    extent = bounds(s.box for solids in parts.values() for s in solids)
    scale = np.linalg.norm(extent[1] - extent[0])
    metadata = {obj.get("object_id") or obj.get("instance_id"): obj for obj in objects}
    placed = []
    plan = []
    for record in records:
        ids = list(dict.fromkeys(record.get("objects", [])))
        verb = record["operation_id"].lower().split("_")
        placement = bool(
            set(verb)
            & {
                "place",
                "mount",
                "install",
                "insert",
                "attach",
                "fixture",
                "assemble",
                "fit",
                "slide",
            }
        )
        specs = record.get("motions")
        if specs is None:
            specs = [{"object_id": k} for k in ids if k in parts and k not in placed and placement]
        tracks = []
        for spec in specs:
            key = spec["object_id"]
            if key not in ids or key not in parts or key in placed:
                raise ValueError(f"Motion must name a new part in the operation: {key}")
            if "motions" not in record:
                item = metadata.get(key, {})
                support = item.get("support") or {}
                if "fastener" in item.get("category", "") or "fastener" in key:
                    spec = dict(spec, kind="review", reason="No installed fastener path")
                elif support.get("object_id") and support["object_id"] not in placed:
                    spec = dict(spec, kind="review", reason="Support not yet located")
            tracks.append(_track(spec, parts, placed, scale))
            placed.append(key)
        focus = [k for k in ids if k in parts]
        plan.append(
            dict(
                operation_id=record["operation_id"],
                tracks=tracks,
                focus=focus,
                installed=placed.copy(),
            )
        )
    return plan
