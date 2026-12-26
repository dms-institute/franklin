# SPDX-License-Identifier: Apache-2.0
"""franklin-environments: check a place, find a fault, look at it, and save it for a simulator."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from physical_agent.harness_gate import harness_instructions_payload

from .place import Place, load
from .report import report
from .systems import find_cause

EXAMPLES = Path(__file__).resolve().parent / "examples"


def examples() -> dict[str, Path]:
    return {path.stem: path for path in sorted(EXAMPLES.glob("*.json"))}


def opened(name: str) -> Place:
    known = examples()
    return load(known[name] if name in known and not Path(name).exists() else name)


def words(place: Place, made: dict) -> str:
    names = {part.id: part.name for part in place.parts}
    lines = [f"{place.name}: {len(place.rooms)} rooms, {len(place.parts)} parts"]
    for part, cause in made["stopped"].items():
        lines.append(f"  STOPPED  {names[part]}" + (
            f", because of {names[cause]}" if cause != part else ""))
    for row in made["due"]:
        if row["days"] is not None and row["days"] <= 14:
            late = f"{-row['days']} days late" if row["days"] < 0 else f"in {row['days']} days"
            lines.append(f"  DUE      {names[row['part']]}, {late}")
    for row in made["circuits"]:
        if row["verdict"] in {"over", "high"}:
            lines.append(f"  LOAD     {names[row['breaker']]}: {row['amps']:.1f} A, "
                         f"{row['share']:.0%} of its rating")
        lines += [f"  CABLE    {names[run['part']]} loses {run['drop_share']:.1%} of its voltage"
                  for run in row["runs"] if run.get("verdict") == "high"]
    for row in made["air"]:
        if row["verdict"] == "rules":
            lines.append(f"  AIR      {row['name']}: run `franklin-environments rules` first")
        elif row["verdict"] == "low":
            lines.append(f"  AIR      {row['name']}: about {row['now']['flow_m3_s']:.3f} m3/s now, "
                         f"needs {row['needs_m3_s']:.3f}")
    lines += [f"  WATER    {names[row['outlet']]}: {max(0, row['kpa']):.0f} kPa while it runs, "
              f"needs {row['needs_kpa']:.0f}" if row["verdict"] == "low" else
              f"  WATER    {names[row['outlet']]}: the pressure does not reach it"
              for row in made["water"] if row["verdict"] in {"low", "short"}]
    if len(lines) == 1:
        lines.append("  Nothing needs attention.")
    if made["heat"] and made["heat"]["watts"] is not None:
        lines.append(f"  Heat loss: {'at least ' if made['heat']['at_least'] else ''}"
                     f"{made['heat']['watts']:.0f} W")
    count = len(made["missing"])
    lines.append(f"  {count or 'No'} {'fact is' if count == 1 else 'facts are'} "
                 "missing from the file")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="franklin-environments", description="Living digital twins of real places.")
    does = parser.add_subparsers(dest="command", required=True)
    does.add_parser("examples", help="list the example places")
    does.add_parser("rules", help="show Franklin's operating rules and how to accept them")
    check = does.add_parser("check", help="what needs attention, and every number behind it")
    check.add_argument("place", help="a place file, or the name of an example")
    check.add_argument("--json", action="store_true", help="print the whole record")
    check.add_argument("--on", type=date.fromisoformat, help="as of this date (YYYY-MM-DD)")
    cause = does.add_parser("cause", help="find what a set of faults has in common")
    cause.add_argument("place")
    cause.add_argument("--failed", nargs="+", required=True, metavar="PART")
    cause.add_argument("--working", nargs="*", default=[], metavar="PART")
    sim = does.add_parser("export", help="save a MuJoCo scene for robots (needs Node)")
    sim.add_argument("place")
    sim.add_argument("output", type=Path, help="the zip to write")
    sim.add_argument("--memory", type=Path, metavar="FILE",
                     help="a memory file of this place: also put its loose things in the scene")
    serve = does.add_parser("serve", help="open the app on this computer")
    serve.add_argument("place", nargs="?")
    serve.add_argument("--port", type=int, default=8790)
    serve.add_argument("--phone", action="store_true",
                       help="also let phones on this network in, with a code")
    serve.add_argument("--address", metavar="HTTPS",
                       help="an https address that you pass on to this computer, for a phone")
    serve.add_argument("--open", metavar="HTTPS", action="append",
                       help="an https address that anyone may use without a code. Every visitor "
                       "has a separate scan, and none of them sees your places")
    serve.add_argument("--keep", type=Path, metavar="FOLDER",
                       help="keep the phones' code and measured places in this folder")
    serve.add_argument("--memory", type=Path, metavar="FOLDER",
                       help="remember the loose things of the place in this folder, and answer "
                       "/api/memory/... Not together with --open")
    tried = does.add_parser("trial", help="test the memory in simulated flats (needs MuJoCo)")
    tried.add_argument("--flats", type=int, default=3)
    tried.add_argument("--no-depth", action="store_true", help="a camera without depth")
    named = does.add_parser("recognise", help="name the things in pictures, on this computer")
    named.add_argument("pictures", nargs="*", type=Path)
    named.add_argument("--get", action="store_true", help="download the detector (42 MB, once)")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"franklin-environments: {error}", file=sys.stderr)
        return 1


def run(args: argparse.Namespace) -> int:
    if args.command == "examples":
        for name, path in examples().items():
            print(f"{name:12} {load(path).name}")
        return 0
    if args.command == "rules":
        rules = harness_instructions_payload()
        print(rules["instructions"])
        print("\nTo accept them for this shell:\n"
              f"  export FRANKLIN_HARNESS_ACK={rules['content_sha256'][:16]}")
        return 0
    if args.command == "serve":
        from .server import latest, serve

        keep = args.keep.expanduser().resolve() if args.keep else None
        place = opened(args.place) if args.place else (keep and latest(keep)) or opened("house")
        memory = args.memory.expanduser().resolve() if args.memory else None
        serve(place, args.port, args.phone, args.address, keep, args.open, memory)
        return 0
    if args.command == "trial":
        import os

        os.environ.setdefault("MUJOCO_GL", "egl")
        from .trial import main as trial

        print(json.dumps(trial(args.flats, not args.no_depth), indent=1))
        return 0
    if args.command == "recognise":
        return recognise(args)
    place = opened(args.place)
    if args.command == "check":
        made = report(place, args.on)
        print(json.dumps(made, indent=1) if args.json else words(place, made))
    elif args.command == "cause":
        print(json.dumps(find_cause(place, args.failed, args.working), indent=1))
    elif args.command == "export":
        from .export import simulator

        memory = None
        if args.memory:
            from .memory import Memory

            if not args.memory.is_file():
                raise ValueError(f"there is no file {args.memory}")
            memory = Memory(place, args.memory)
        args.output.write_bytes(simulator(place, memory))
        print(f"{args.output}: {args.output.stat().st_size / 1e6:.1f} MB. "
              "Unzip it and open home.xml in MuJoCo 3 or later.")
    return 0


def recognise(args: argparse.Namespace) -> int:
    import cv2

    from .recognise import MODEL, Dfine, fetch

    if args.get:
        print(f"{MODEL['name']} ({MODEL['license']}, {MODEL['source']}): {fetch()}")
    if not args.pictures:
        return 0
    detector = Dfine()
    for path in args.pictures:
        picture = cv2.imread(str(path))
        if picture is None:
            raise ValueError(f"{path} is not a picture")
        for one in detector(picture):
            word = "" if one.sure >= detector.sure_from else "  (a person has to confirm this)"
            print(f"{path.name}: {one.kind}, right in {one.sure:.0%} of such cases{word}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
