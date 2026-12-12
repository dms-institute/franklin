#!/usr/bin/env python3
"""Run bounded, version-controlled Franklin design requests in CI.

This runner is for repository-owned, public design drafts, not confidential data.
It has no deployment credentials and never modifies HWR. Each request is replayed
from scratch in a fresh checkout. Exported packages remain draft artifacts.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "agent-results"
REQUEST = ROOT / "agent-requests" / "request.json"
ALLOWED = {"status", "parts", "open", "decompose", "add", "mate", "inspect",
           "part", "save", "verify", "analyse"}
SESSION_COMMANDS = {"add", "mate", "inspect", "part", "save", "verify", "analyse"}
SLUG = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}$")
VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?$")


def main() -> int:
    OUT.mkdir(exist_ok=True)
    report = {"physical_validation": False, "ok": False, "steps": []}
    try:
        if REQUEST.stat().st_size > 128_000:
            raise ValueError("request exceeds 128 KB")
        request = json.loads(REQUEST.read_text(encoding="utf-8"))
        steps = request["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= 100:
            raise ValueError("provide 1 to 100 steps")
        spec = importlib.util.spec_from_file_location("franklin_bridge", ROOT / "scripts/physide-bridge.py")
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)
        bridge._bootstrap(ROOT)
        session_id = None
        for index, raw in enumerate(steps):
            if not isinstance(raw, dict):
                raise ValueError("each step must be an object")
            args = dict(raw)
            command = args.get("command")
            if command == "export":
                if not session_id:
                    raise ValueError("open a session before exporting")
                from physical_agent.hardware.device_package import export_device_package, validate_device_package

                package_id = args.get("package_id")
                version = args.get("version")
                if not isinstance(package_id, str) or not SLUG.fullmatch(package_id):
                    raise ValueError("invalid package_id")
                if not isinstance(version, str) or not VERSION.fullmatch(version):
                    raise ValueError("invalid version")
                session = bridge._open_session(ROOT, bridge._get_registry(ROOT), session_id)
                if not session.assembly.instances:
                    raise ValueError("cannot export empty assembly")
                target = OUT / f"{package_id}-{version}.fdev.zip"
                result = export_device_package(
                    session.assembly, target, package_id=package_id,
                    version=version, title=args.get("title") or package_id,
                    description=args.get("description"),
                )
                validation = validate_device_package(target)
                if not result.get("ok") or not validation.get("ok") or validation.get("physical_validation"):
                    target.unlink(missing_ok=True)
                    raise ValueError(f"draft package validation failed: {validation}")
                result = {"ok": True, "export": result, "validation": validation}
            else:
                if command not in ALLOWED:
                    raise ValueError(f"unsupported command: {command}")
                if command == "open":
                    if "path" in args or "document_id" in args:
                        raise ValueError("open accepts a catalogue sample or empty session only")
                if command in SESSION_COMMANDS:
                    if not session_id:
                        raise ValueError("open a session first")
                    args["session_id"] = session_id
                result = bridge.COMMANDS[command](ROOT, args)
                if command == "open":
                    session_id = result.get("session_id")
                    if not session_id:
                        raise ValueError("Franklin did not return a session ID")
            report["steps"].append({"index": index, "command": command, "result": result})
            if not result.get("ok", False):
                raise RuntimeError(f"step {index} ({command}) failed")
        report["ok"] = True
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        (OUT / "report.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
        print(json.dumps({"ok": report["ok"], "completed_steps": len(report["steps"]),
                          "error": report.get("error"), "physical_validation": False}))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
