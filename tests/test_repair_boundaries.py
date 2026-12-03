"""Geometry boundary behavior and safe fallbacks for formation repair."""
from copy import deepcopy

import pytest

import app.repair as repair
from test_three_column_repair import make_three_columns


def formation(points):
    return {"name": "Opening", "dancers": [
        {"id": f"D{i}", "x": x, "y": y} for i, (x, y) in enumerate(points)
    ]}


def test_validator_reports_an_unremoved_absent_dancer():
    source = {"stage": {"width": 12, "height": 8},
              "formations": [formation([(2, 2), (5, 2)])]}
    assert any("unavailable dancer" in error for error in repair.validate(source, "D0"))


def test_two_row_detection_rejects_inconsistent_spacing():
    assert not repair.is_two_row_formation(formation([
        (2, 2), (4, 2), (9, 2), (2, 5), (4, 5), (6, 5)
    ]))
    with pytest.raises(ValueError, match="Not a two-row formation"):
        repair.repair_two_rows(formation([(2, 2), (4, 2)]), "D0")


@pytest.mark.parametrize('points', [
    [(2, 2), (4, 2), (2, 5)],
    [(2, 2), (2.2, 2), (2.4, 2), (2, 5), (2.2, 5), (2.4, 5)],
])
def test_two_row_repair_preserves_positions_when_fewer_than_two_or_too_close(points):
    original = formation(points)
    result = repair.repair_two_rows(original, 'D0')
    assert result == original['dancers'][1:]


def test_small_diagonal_and_staggered_repairs_preserve_survivors():
    original = formation([(2, 2), (4, 4)])
    assert repair.repair_diagonal(original, 'D0') == original['dancers'][1:]
    assert repair.repair_staggered(original, 'Unknown') == original['dancers']
    assert repair.repair_staggered(original, 'D0') == original['dancers'][1:]
    assert not repair.is_staggered_formation(formation([
        (2, 2), (4, 2), (8, 2), (2, 5), (4, 5), (6, 5), (8, 5)
    ]))


def test_column_repair_checks_stage_fit_and_center_preservation():
    original = make_three_columns()
    assert repair._column_candidates(original, 'D2', {'width': 1, 'height': 1}) == []
    source = {'stage': {'width': 38, 'height': 28}, 'formations': [original]}
    result = repair.repair(source, 'D2', 'preserve_center')
    assert result['valid']
    assert len(result['routine']['formations'][0]['dancers']) == 11
    assert all(repair.validate(option['routine'], 'D2') == [] for option in result['alternatives'])


def test_column_and_local_repair_fallbacks_preserve_the_surviving_roster():
    original = formation([(2, 2), (4, 4)])
    assert repair.repair_three_columns(original, 'D0') == original['dancers'][1:]
    assert repair.repair_local(original, 'Unknown', 'minimize_changes', {'width': 12, 'height': 8}) == original['dancers']
    assert repair.repair_local(formation([(2, 2)]), 'D0', 'minimize_changes', {'width': 12, 'height': 8}) == []
    outside = formation([(2, 2), (100, 100)])
    assert repair.repair_local(outside, 'D0', 'minimize_changes', {'width': 12, 'height': 8}) == outside['dancers'][1:]


def test_invalid_other_formation_prevents_offering_column_alternatives():
    source = {'stage': {'width': 38, 'height': 28}, 'formations': [make_three_columns()]}
    other = deepcopy(source['formations'][0])
    other['name'] = 'Outside'
    other['dancers'][0]['x'] = 1000
    source['formations'].append(other)
    result = repair.repair(source, 'D2')
    assert result['valid'] is False
    assert result['alternatives'] == []


def test_two_row_collision_uses_valid_local_fallback():
    original = formation([(2, 2), (4, 2), (6, 2),
                          (2.75, 2.2), (4.75, 2.2), (6.75, 2.2)])
    source = {'stage': {'width': 12, 'height': 8}, 'formations': [original]}
    assert repair.validate(source) == []
    shaped = repair.repair_two_rows(original, 'D0')
    assert repair.validate({'stage': source['stage'], 'formations': [{**original, 'dancers': shaped}]})
    result = repair.repair(source, 'D0')
    assert result['valid'] is True
    assert repair.validate(result['routine'], 'D0') == []
