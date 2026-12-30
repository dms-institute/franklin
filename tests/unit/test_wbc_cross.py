"""The balance loop's fast cross product must be the ordinary one."""

import numpy as np

from physical_agent.hardware.wbc import _cross


def test_cross_matches_numpy_exactly_for_vectors_and_columns():
    rng = np.random.default_rng(0)
    a, b, columns = rng.normal(size=3), rng.normal(size=3), rng.normal(size=(3, 8))
    assert np.array_equal(_cross(a, b), np.cross(a, b))
    assert np.array_equal(_cross(a, columns), np.cross(a, columns.T).T)
