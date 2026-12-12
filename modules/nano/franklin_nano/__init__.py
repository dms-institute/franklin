"""Franklin Nano — an optional Franklin module for nanoscale engineering.

Franklin Core must run normally without this package installed, so nothing
under ``src/physical_agent`` may import it. The dependency points one way:
Nano may read Franklin's types, Franklin may not read Nano's. A design in
Franklin Core references a Nano result by artifact id and never needs to
understand its internal representation.

What this module is
-------------------
Not a nanotechnology simulator. It is a system that decides *what* to compute.
Given a question about a material, it selects the cheapest level of physics
that can answer it to the tolerance asked, chains levels together when the
cheap one needs a parameter only an expensive one can supply, and charges the
plan for fidelity nobody asked for.

The ladder runs from electronic structure (Level 0) to a learned surrogate
(Level 5). Level index is *depth of physics*, not cost: Level 0 is the most
expensive and Level 5 the cheapest, which is exactly why the selection problem
is worth having.

Availability
------------
``capabilities()`` reports which levels are actually wired. Levels 0 and 1
front external quantum-chemistry and molecular-dynamics engines and stay
unavailable until such an engine is present; they do not fall back to a
cheaper approximation wearing their name. A plan that needs an unavailable
level is reported as unsatisfiable rather than silently downgraded.
"""

from __future__ import annotations

__version__ = "0.2.0"

__all__ = [
    "Level",
    "NanoSystem",
    "Provenance",
    "Quantity",
    "Question",
    "capabilities",
    "default_ladder",
    "plan_for",
]


def __getattr__(name: str):
    # Lazy: importing the package should cost nothing. The simulation levels
    # pull in numpy and the identification stack, and a caller that only wants
    # to ask whether Nano exists should not pay for that.
    if name in {"Provenance", "Quantity"}:
        from .core.provenance import Provenance, Quantity

        return {"Provenance": Provenance, "Quantity": Quantity}[name]
    if name == "NanoSystem":
        from .core.system import NanoSystem

        return NanoSystem
    if name == "Question":
        from .core.question import Question

        return Question
    if name == "Level":
        from .simulation.ladder import Level

        return Level
    if name in {"default_ladder", "plan_for", "capabilities"}:
        from .simulation.ladder import capabilities, default_ladder, plan_for

        return {
            "default_ladder": default_ladder,
            "plan_for": plan_for,
            "capabilities": capabilities,
        }[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
