"""The tissue sheet's arithmetic, against answers known in closed form."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "modules" / "bio"))

from franklin_bio.tissue import TissueError, simulate_bioelectric  # noqa: E402
from franklin_bio.tissue import example_tissue_specs  # noqa: E402
from franklin_bio.tissue.sheet import correlation, div_grad, pattern_field  # noqa: E402


def test_div_grad_matches_the_discrete_eigenvalue_of_a_sine():
    n, dx = 32, 0.1
    wave = np.tile(np.sin(2 * np.pi * np.arange(n) / n), (n, 1))
    eigenvalue = -4 * np.sin(np.pi / n) ** 2 / dx**2
    np.testing.assert_allclose(div_grad(np.full((n, n), 3.0), wave, dx), 3 * eigenvalue * wave, atol=1e-10)


def test_div_grad_conserves_the_total_when_conductance_varies():
    field = pattern_field("noise", 16, seed=2)
    assert abs(div_grad(pattern_field("ring", 16), field, 0.1).sum()) < 1e-9


def test_correlation_of_a_constant_is_zero_not_nan():
    assert correlation(np.ones((8, 8)), pattern_field("gradient", 8)) == 0.0


def test_unknown_pattern_is_refused():
    with pytest.raises(TissueError, match="unknown pattern"):
        pattern_field("spiral", 8)


def test_examples_restore_and_smear_as_their_notes_say():
    specs = example_tissue_specs()
    restored = simulate_bioelectric(specs["restore"])
    smeared = simulate_bioelectric(specs["isotropic_smear"])
    assert restored.restored()
    assert smeared.stable and smeared.sharpness_ratio < 0.8
