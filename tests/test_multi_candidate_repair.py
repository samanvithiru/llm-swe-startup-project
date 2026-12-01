from app.priority_repair import repair_with_requirements
from app.repair import validate


def sample_routine():
    return {
        "stage": {"width": 12, "height": 8},
        "formations": [
            {
                "name": "Horizontal Row",
                "dancers": [
                    {"id": "A", "x": 2, "y": 4},
                    {"id": "B", "x": 4, "y": 4},
                    {"id": "C", "x": 6, "y": 4},
                    {"id": "D", "x": 8, "y": 4},
                    {"id": "E", "x": 10, "y": 4},
                ],
            }
        ],
    }


def get_requirements():
    return {
        "primary_priority": "symmetry",
        "secondary_priorities": [
            "minimize_dancers_moved"
        ],
        "constraints": {},
    }


# Check that multiple repair options are returned
def test_returns_multiple_candidates():
    result = repair_with_requirements(
        sample_routine(), "A", get_requirements()
    )

    assert 2 <= len(result["candidates"]) <= 3


# Check that every candidate is valid
def test_all_candidates_are_valid():
    result = repair_with_requirements(
        sample_routine(), "A", get_requirements()
    )

    for candidate in result["candidates"]:
        assert validate(candidate["routine"], "A") == []


# Check that no two candidates have identical positions
def test_candidates_are_unique():
    result = repair_with_requirements(
        sample_routine(), "A", get_requirements()
    )

    layouts = set()

    for candidate in result["candidates"]:
        positions = tuple(
            tuple(sorted(
                (d["id"], d["x"], d["y"])
                for d in formation["dancers"]
            ))
            for formation in candidate["routine"]["formations"]
        )

        assert positions not in layouts
        layouts.add(positions)


# Check that each candidate has scoring information
def test_candidates_include_metrics():
    result = repair_with_requirements(
        sample_routine(), "A", get_requirements()
    )

    for candidate in result["candidates"]:
        scores = candidate["score_breakdown"]

        assert "moved_dancers" in scores
        assert "total_displacement" in scores
        assert "symmetry_error" in scores
        assert "center_displacement" in scores


# Check that the highest ranked candidate is the default
def test_best_candidate_is_default():
    result = repair_with_requirements(
        sample_routine(), "A", get_requirements()
    )

    assert result["routine"] == result["candidates"][0]["routine"]