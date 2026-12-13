"""Render a Franklin scene as a preview, or provide its accepted operation trace."""

import argparse
import json
from pathlib import Path

from .preview import scene_steps, write_preview
from .renderer import render_tutorial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trace", type=Path)
    args = parser.parse_args()
    scene = json.loads(args.scene.read_text(encoding="utf-8"))
    if scene.get("length_unit", "m") != "m":
        parser.error("The scene must use metres.")
    scene.setdefault("name", scene.get("scene_id", "Assembly"))
    if args.trace:
        render_tutorial(
            json.loads(args.trace.read_text(encoding="utf-8")),
            args.output,
            title=scene["name"],
            scene_objects=scene["objects"],
        )
        result = json.loads((args.output / "manifest.json").read_text())
    else:
        result = write_preview(scene, scene_steps(scene), None, args.output)
    video = result["video"]
    if video["status"] != "rendered":
        parser.error(video["reason"])
    print(args.output / video["file"])


if __name__ == "__main__":
    main()
