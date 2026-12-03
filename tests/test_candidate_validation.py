"""Malformed candidate rejection and geometric candidate-generation boundaries."""
from copy import deepcopy

import pytest

import app.priority_repair as priority
from app.repair import repair_with_requirements


def source():
    return {"stage": {"width": 12, "height": 8}, "formations": [{
        "name": "Opening", "dancers": [
            {"id": name, "x": x, "y": 4} for name, x in zip("ABCDE", [2, 4, 6, 8, 10])
        ]
    }]}


def requirements():
    return {"primary_priority": "symmetry", "secondary_priorities": [], "constraints": {}}


@pytest.mark.parametrize("failure", [
    "not_object", "bad_label", "no_routine", "stage", "formation_count", "name",
    "duplicate_dancer", "wrong_dancer", "nan", "nonnumeric", "formations_type",
])
def test_candidate_ranking_discards_malformed_layouts(failure):
    routine = deepcopy(source())
    routine["formations"][0]["dancers"] = routine["formations"][0]["dancers"][1:]
    option = {"label": "Proposed", "routine": routine}
    if failure == "not_object":
        option = None
    elif failure == "bad_label":
        option["label"] = 42
    elif failure == "no_routine":
        option["routine"] = None
    elif failure == "stage":
        routine["stage"]["width"] = 20
    elif failure == "formation_count":
        routine["formations"] = []
    elif failure == "formations_type":
        routine["formations"] = {}
    elif failure == "name":
        routine["formations"][0]["name"] = "Wrong"
    elif failure == "duplicate_dancer":
        routine["formations"][0]["dancers"][0]["id"] = "C"
    elif failure == "wrong_dancer":
        routine["formations"][0]["dancers"][0]["id"] = "Z"
    else:
        routine["formations"][0]["dancers"][0]["x"] = float('nan') if failure == "nan" else "left"
    assert priority.rank_candidates(source(), "A", [option], requirements()) == []


def test_ranking_rejects_unknown_absence_and_invalid_source():
    with pytest.raises(ValueError, match="Unknown dancer"):
        priority.rank_candidates(source(), "Unknown", [], requirements())
    broken = source()
    broken["formations"][0]["dancers"][0]["x"] = -1
    with pytest.raises(ValueError, match="invalid source"):
        priority.rank_candidates(broken, "A", [], requirements())


def test_two_person_routine_produces_a_valid_single_survivor():
    routine = source()
    routine["formations"][0]["dancers"] = routine["formations"][0]["dancers"][:2]
    result = repair_with_requirements(routine, "A", requirements())
    assert result["valid"]
    assert result["routine"]["formations"][0]["dancers"][0]["id"] == "B"


def test_empty_candidate_search_returns_an_actionable_failure(monkeypatch):
    monkeypatch.setattr(priority, "_generate_candidates", lambda *args: [])
    with pytest.raises(ValueError, match="No valid repair"):
        repair_with_requirements(source(), "A", requirements())


@pytest.mark.parametrize("points,missing,width", [
    ([(2, 4), (4, 4), (9, 4)], "A", 12),
    ([(2, 4), (4, 4), (6, 4)], "Unknown", 12),
    ([(2, 4), (4, 4), (6, 4)], "A", 1),
])
def test_row_centering_declines_irregular_unknown_and_unfittable_rows(points, missing, width):
    routine = {"stage": {"width": width, "height": 8}, "formations": [{
        "name": "Row", "dancers": [{"id": name, "x": x, "y": y}
                                   for name, (x, y) in zip("ABC", points)]
    }]}
    assert priority._center_affected_horizontal_rows(routine, missing, "stage") is None


def test_row_centering_declines_duplicate_absence_records_with_one_survivor():
    routine = source()
    routine["formations"][0]["dancers"] = [
        {"id": "A", "x": 2, "y": 4}, {"id": "A", "x": 4, "y": 4},
        {"id": "B", "x": 6, "y": 4},
    ]
    assert priority._center_affected_horizontal_rows(routine, "A", "stage") is None
