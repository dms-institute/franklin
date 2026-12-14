import pytest
from physical_agent.hardware.aerial import (
    AerialRequirement,
    design_multirotor,
    evaluate_aerial_selection,
)


def test_four_channel_board_is_counted_once():
    nominal = design_multirotor(AerialRequirement()).report
    selected = nominal.selection.model_copy(deep=True)
    selected.esc.performance.update(physical_boards=1, channels=4)
    result = evaluate_aerial_selection(
        nominal.requirement, selected, assumptions=nominal.assumptions
    )
    assert result.mass.escs_kg == selected.esc.mass_kg
    assert nominal.mass.takeoff_mass_kg - result.mass.takeoff_mass_kg == pytest.approx(
        3 * selected.esc.mass_kg
    )
    selected.esc.performance.update(channels=2)
    with pytest.raises(ValueError, match="channel coverage"):
        evaluate_aerial_selection(nominal.requirement, selected)
