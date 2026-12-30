"""The acoustoelectric feasibility check, and the examples that use the gates."""

import math

import pytest

from franklin_nano.compatibility import acoustoelectric as ae
from franklin_nano.examples import mvp_colloidal_reservoir, optical_swarm


def test_parallel_foci_do_not_buy_throughput_under_a_fixed_power_budget():
    one = ae.estimate(parallel_foci=1)
    many = ae.estimate(parallel_foci=64)
    assert many.signal_v == pytest.approx(one.signal_v / 8)
    assert many.seconds_per_voxel == pytest.approx(one.seconds_per_voxel)


def test_saline_sensing_is_far_too_slow_for_a_frame():
    finding = ae.check_frame_rate(ae.estimate())
    assert not finding.passed
    assert finding.measured > finding.required


def test_excess_pressure_fails_the_safety_gate():
    assert ae.check_safety(ae.estimate()).passed
    assert not ae.check_safety(ae.estimate(surface_pressure_mpa=20.0)).passed


def test_a_crushed_matrix_is_refused_rather_than_extrapolated():
    pressure = 0.6e6
    with pytest.raises(ValueError, match="linear limit"):
        ae.tunnelling_ae_constant(matrix_modulus_pa=1.0e6, pressure_pa=pressure)
    softest = ae.minimum_matrix_modulus_pa(pressure) * 1.001
    assert math.isfinite(
        ae.tunnelling_ae_constant(matrix_modulus_pa=softest, pressure_pa=pressure)
    )


def test_optical_swarm_example_writes_its_report(tmp_path, monkeypatch):
    monkeypatch.setattr(optical_swarm, "OUTPUT_DIR", tmp_path)
    optical_swarm.main()
    assert (tmp_path / "optical_swarm.json").exists()


def test_reservoir_example_builds_its_candidate():
    system = mvp_colloidal_reservoir.candidate(amplitude_v=0.25)
    assert system.conditions["drive_amplitude_v"].value == 0.25
