"""Degenerate geometry, conservative rejection and verifier-failure behavior."""
from copy import deepcopy

import pytest

import app.pdf_repair as pdf

STAGE = {"width": 38, "height": 28}


def people(points):
    return [{"id": f"D{i}", "x": x, "y": y} for i, (x, y) in enumerate(points)]


def test_empty_geometry_and_single_survivor_have_defined_results():
    assert pdf._median([]) == 0
    assert pdf._symmetry([], 'x', 19) == 0
    assert not pdf._valid(people([(2, 2), (2.2, 2)]), STAGE)
    assert pdf._reflow(people([(2, 2), (4, 2)]), 'D0', 'x', 'original') == {}
    original = people([(2, 2), (4, 2)])
    result, info = pdf.repair_pdf_formation({'dancers': original}, 'Unknown', 'minimize_changes', STAGE)
    assert result == original and info == {}
    assert pdf.repair_pdf_formation({'dancers': original[:1]}, 'D0', 'minimize_changes', STAGE) == ([], {})


@pytest.mark.parametrize('xs,missing', [
    ([2, 2, 2, 2, 2], 'D0'),
    ([2, 2.3, 2.6, 10, 10.3, 10.6], 'D0'),
    ([2, 4, 12, 14, 16, 18], 'D0'),
    ([2, 2.1, 3.1, 10, 11, 12], 'D0'),
    ([2, 2.4, 3.4, 10, 11, 12], 'D0'),
    ([2, 3.3, 4.3, 5.3, 12, 13, 14], 'D0'),
])
def test_subgroups_reject_degenerate_uneven_or_excessively_shifted_rows(xs, missing):
    original = people([(x, 7) for x in xs])
    snapshot = deepcopy(original)
    assert pdf._repair_separated_group(original, missing, 'minimize_changes', STAGE) is None
    assert original == snapshot


@pytest.mark.parametrize('duplicate_positions', [[0, 1], [0, 3]])
def test_subgroups_reject_duplicate_absence_records(duplicate_positions):
    original = people([(2, 7), (3, 7), (4, 7), (5, 7), (12, 7), (13, 7), (14, 7)])
    if duplicate_positions == [0, 1]:
        original.pop(3)
    for index in duplicate_positions:
        original[index]['id'] = 'Absent'
    assert pdf._repair_separated_group(original, 'Absent', 'minimize_changes', STAGE) is None


def test_subgroup_candidate_must_fit_stage_and_pass_order_verification(monkeypatch):
    original = people([(2, 7), (6, 7), (10, 7), (19, 7), (23, 7), (27, 7)])
    assert pdf._repair_separated_group(original, 'D0', 'minimize_changes', {'width': 12, 'height': 10}) is None
    monkeypatch.setattr(pdf, '_order_preserved', lambda *args: False)
    assert pdf._repair_separated_group(original, 'D0', 'minimize_changes', STAGE) is None


@pytest.mark.parametrize('xs,missing', [
    ([2, 2.4, 2.8, 3.2, 3.6], 'D2'),
    ([2, 3, 5, 6, 7], 'D2'),
    ([2, 3, 4, 5, 5.7], 'D0'),
    ([2, 3, 3.7, 4.4, 5.4], 'D2'),
])
def test_local_fallback_declines_tight_irregular_endpoint_and_low_benefit_repairs(xs, missing):
    original = people([(x, 7) for x in xs])
    assert pdf._local_fallback(original, missing, 'minimize_changes', STAGE) is None


def test_local_fallback_rejects_candidates_that_cannot_fit_the_stage():
    original = people([(2, 7), (2.605, 7), (3.21, 7), (3.855, 7),
                       (4.5, 7), (5.105, 7), (5.71, 7)])
    assert pdf._local_fallback(original, 'D3', 'minimize_changes', {'width': 1, 'height': 1}) is None


def test_tiny_cluster_and_large_travel_do_not_force_a_repair():
    for points in [
        [(2, 2), (2.4, 2.2), (2.8, 2.4), (10, 9), (20, 1)],
        [(2, 2), (4, 2), (30, 2), (2, 20), (2.7, 20), (3.4, 20), (4.1, 20), (4.8, 20), (5.5, 20)],
    ]:
        original = people(points)
        after, _ = pdf.repair_pdf_formation({'dancers': original}, 'D1', 'minimize_changes', STAGE)
        assert {p['id'] for p in after} == {p['id'] for p in original} - {'D1'}
        assert all(0 <= p['x'] <= 38 and 0 <= p['y'] <= 28 for p in after)


def test_main_optimizer_rejects_rows_when_order_cannot_be_verified(monkeypatch):
    original = people([(3, 8), (7, 8), (11, 8), (15, 8), (19, 8)])
    monkeypatch.setattr(pdf, '_order_preserved', lambda *args: False)
    after, _ = pdf.repair_pdf_formation({'dancers': original}, 'D2', 'minimize_changes', STAGE)
    assert {p['id'] for p in after} == {'D0', 'D1', 'D3', 'D4'}
    assert pdf._valid(after, STAGE)
