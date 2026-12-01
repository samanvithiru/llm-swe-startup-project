from app.priority_repair import (
    _generate_candidates,
    repair_with_requirements,
)
from app.repair import repair, validate


def sample_routine():
    return {
        "stage": {
            "width": 12,
            "height": 8
        },
        "formations": [
            {
                "name": "Horizontal Row",
                "dancers": [
                    {"id": "A", "x": 2, "y": 4},
                    {"id": "B", "x": 4, "y": 4},
                    {"id": "C", "x": 6, "y": 4},
                    {"id": "D", "x": 8, "y": 4},
                    {"id": "E", "x": 10, "y": 4}
                ]
            }
        ]
    }


def requirements(priority, constraints=None):
    return {
        "primary_priority": priority,
        "secondary_priorities": [],
        "constraints": constraints or {}
    }


# Check that AI considers the existing manual repair
def test_manual_repair_is_included():
    routine = sample_routine()

    manual = repair(routine, "A", "minimize_changes")
    candidates = _generate_candidates(routine, "A")

    assert any(
        candidate["routine"] == manual["routine"]
        for candidate in candidates
    )


# Check that every candidate includes formation quality metrics
def test_formation_quality_metrics():
    result = repair_with_requirements(
        sample_routine(),
        "A",
        requirements("symmetry")
    )

    for candidate in result["candidates"]:
        scores = candidate["score_breakdown"]

        assert "shape_distortion" in scores
        assert "spacing_error" in scores


# Check that symmetry is still a supported priority
def test_custom_symmetry_priority():
    result = repair_with_requirements(
        sample_routine(),
        "A",
        requirements("symmetry")
    )

    scores = [
        candidate["score_breakdown"]["symmetry_error"]
        for candidate in result["candidates"]
    ]

    assert scores[0] == min(scores)


# Check that movement preferences are respected
def test_custom_movement_priority():
    result = repair_with_requirements(
        sample_routine(),
        "A",
        requirements("minimize_dancers_moved")
    )

    scores = [
        candidate["score_breakdown"]["moved_dancers"]
        for candidate in result["candidates"]
    ]

    assert scores[0] == min(scores)


# Check that strict movement limits are respected
def test_movement_constraint():
    result = repair_with_requirements(
        sample_routine(),
        "A",
        requirements(
            "symmetry",
            {"max_dancers_moved": 0}
        )
    )

    for candidate in result["candidates"]:
        assert candidate["score_breakdown"]["moved_dancers"] == 0


# Check that every returned formation is valid
def test_all_hybrid_candidates_are_valid():
    result = repair_with_requirements(
        sample_routine(),
        "A",
        requirements("symmetry")
    )

    assert 1 <= len(result["candidates"]) <= 3

    for candidate in result["candidates"]:
        assert validate(candidate["routine"], "A") == []


# Check that the repair does not return duplicate layouts
def test_hybrid_candidates_are_unique():
    result = repair_with_requirements(
        sample_routine(),
        "A",
        requirements("symmetry")
    )

    layouts = set()

    for candidate in result["candidates"]:
        fingerprint = tuple(
            tuple(sorted(
                (p["id"], round(p["x"], 5), round(p["y"], 5))
                for p in formation["dancers"]
            ))
            for formation in candidate["routine"]["formations"]
        )

        assert fingerprint not in layouts
        layouts.add(fingerprint)