"""A checkout without the unpublished Nano files must say so, not crash."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "nano"))

from franklin_nano.optimization import loop  # noqa: E402
from franklin_nano.simulation.ladder import Level, capabilities  # noqa: E402

MODEL = "franklin_nano.simulation.surrogate.model"


@pytest.fixture
def no_surrogate(monkeypatch):
    """The surrogate file absent, whether or not this checkout has it."""

    class Hide:
        def find_spec(self, name, path=None, target=None):
            if name == MODEL:
                raise ModuleNotFoundError(f"No module named {name!r}", name=name)

    monkeypatch.delitem(sys.modules, MODEL, raising=False)
    monkeypatch.setattr(sys, "meta_path", [Hide(), *sys.meta_path])


def test_ladder_keeps_the_surrogate_rung_and_says_why_it_is_missing(no_surrogate):
    rows = [r for r in capabilities() if r["level"] == int(Level.SURROGATE)]
    assert [r["status"] for r in rows] == ["missing"]
    assert "not included" in rows[0]["unavailable_reason"]


def test_optimise_refuses_before_spending_the_expensive_budget(no_surrogate):
    calls = []
    space = loop.DesignSpace(bounds={"a": (0.0, 1.0)}, apply=lambda system, design: system)
    with pytest.raises(RuntimeError, match="not included"):
        loop.optimise(
            None, space, lambda system: calls.append(1) or (0.0, {}), baseline={"a": 0.5}
        )
    assert calls == []


def test_a_broken_surrogate_is_not_mistaken_for_a_missing_one():
    from franklin_nano.simulation.surrogate import absent

    assert absent.is_missing(ModuleNotFoundError("x", name=MODEL))
    assert not absent.is_missing(ModuleNotFoundError("x", name="scipy"))
