"""Advanced AI repair candidate generation and objective-aware ranking.

Generates, validates, and ranks multiple formation repair options
based on the captain's priorities.
"""

from copy import deepcopy
from math import hypot, isfinite
from statistics import median
from itertools import combinations

from app.ai_requirements import validate_ai_requirements

MOVEMENT_EPSILON = 1e-5


def _has_correct_roster(source, missing, proposed):
    if not isinstance(proposed, dict) or proposed.get("stage") != source.get("stage"):
        return False

    old_forms = source.get("formations", [])
    new_forms = proposed.get("formations", [])

    if not isinstance(new_forms, list) or len(new_forms) != len(old_forms):
        return False

    for old, new in zip(old_forms, new_forms):
        if new.get("name") != old.get("name"):
            return False

        expected = [
            p["id"] for p in old["dancers"]
            if p["id"] != missing
        ]

        actual = [
            p.get("id") for p in new.get("dancers", [])
        ]

        if len(actual) != len(expected) or len(actual) != len(set(actual)):
            return False

        if set(actual) != set(expected):
            return False

        for p in new["dancers"]:
            if (
                not isinstance(p.get("x"), (int, float))
                or not isinstance(p.get("y"), (int, float))
                or not isfinite(p["x"])
                or not isfinite(p["y"])
            ):
                return False

    return True


def _formation_quality(source, proposed):
    """Measure how well a repair preserves the original formation."""

    shape_distortion = 0.0
    spacing_error = 0.0

    for before, after in zip(
        source["formations"],
        proposed["formations"]
    ):
        original = {
            p["id"]: p for p in before["dancers"]
        }

        dancers = after["dancers"]

        # Compare distances between surviving dancers
        for a, b in combinations(dancers, 2):

            old_a = original[a["id"]]
            old_b = original[b["id"]]

            old_distance = hypot(
                old_a["x"] - old_b["x"],
                old_a["y"] - old_b["y"]
            )

            new_distance = hypot(
                a["x"] - b["x"],
                a["y"] - b["y"]
            )

            if old_distance > MOVEMENT_EPSILON:
                shape_distortion += (
                    abs(new_distance - old_distance)
                    / old_distance
                )

        # Measure spacing consistency in horizontal rows
        rows = {}

        for p in dancers:
            rows.setdefault(
                round(p["y"], 2), []
            ).append(p["x"])

        for xs in rows.values():

            if len(xs) < 3:
                continue

            xs = sorted(xs)

            gaps = [
                b - a
                for a, b in zip(xs, xs[1:])
            ]

            average = sum(gaps) / len(gaps)

            spacing_error += sum(
                abs(gap - average)
                for gap in gaps
            ) / len(gaps)

    return {
        "shape_distortion": round(shape_distortion, 8),
        "spacing_error": round(spacing_error, 8)
    }


def _metrics(source, option):
    proposed = option["routine"]

    changed, total, center_movement = 0, 0.0, 0.0
    symmetry, uneven = 0.0, 0.0

    stage = source["stage"]
    cx = stage["width"] / 2
    cy = stage["height"] / 2

    for before_form, after_form in zip(
        source["formations"], proposed["formations"]
    ):
        old = {
            p["id"]: p for p in before_form["dancers"]
        }

        pts = after_form["dancers"]

        # Calculate how much each dancer moves
        for p in pts:
            before = old[p["id"]]

            delta = hypot(
                p["x"] - before["x"],
                p["y"] - before["y"]
            )

            total += delta

            if delta > MOVEMENT_EPSILON:
                changed += 1

            distance_to_center = hypot(
                before["x"] - cx,
                before["y"] - cy
            )

            center_movement += delta / (1 + distance_to_center)

        # Measure symmetry using the stage's vertical centerline
        for p in pts:
            mirror_x = 2 * cx - p["x"]

            symmetry += min(
                (
                    hypot(
                        q["x"] - mirror_x,
                        q["y"] - p["y"]
                    )
                    for q in pts
                ),
                default=0.0,
            )

        # Penalize uneven spacing in horizontal rows
        rows = {}

        for p in pts:
            rows.setdefault(
                round(float(p["y"]), 2), []
            ).append(p["x"])

        for xs in rows.values():
            if len(xs) < 3:
                continue

            sorted_x = sorted(xs)

            gaps = [
                b - a
                for a, b in zip(sorted_x, sorted_x[1:])
            ]

            mean = sum(gaps) / len(gaps)

            uneven += sum(
                (g - mean) ** 2 for g in gaps
            ) / len(gaps)

    return {
        "minimize_dancers_moved": changed,
        "minimize_total_distance": round(total, 8),
        "symmetry": round(symmetry + 0.25 * uneven, 8),
        "preserve_center": round(center_movement, 8),
    }


def rank_candidates(source, missing, candidates, requirements):
    """Filter invalid candidates and rank them by captain priorities."""

    from app.repair import validate

    req = validate_ai_requirements(requirements)

    if not any(
        p["id"] == missing
        for f in source["formations"]
        for p in f["dancers"]
    ):
        raise ValueError(f"Unknown dancer: {missing}")

    if validate(source):
        raise ValueError("Cannot optimize an invalid source routine.")

    ranked = []

    max_moved = req["constraints"].get("max_dancers_moved")

    priority_order = [
        req["primary_priority"],
        *req["secondary_priorities"]
    ]

    # Add remaining priorities as tie breakers
    priority_order += [
        p for p in (
            "minimize_dancers_moved",
            "minimize_total_distance",
            "symmetry",
            "preserve_center"
        )
        if p not in priority_order
    ]

    for option in candidates:
        if (
            not isinstance(option, dict)
            or not isinstance(option.get("label"), str)
        ):
            continue

        routine = option.get("routine")

        # Make sure the correct dancers are present
        if not _has_correct_roster(source, missing, routine):
            continue

        # Reject invalid formations
        if validate(routine, missing):
            continue

        scores = _metrics(source, option)

        # Calculate formation quality metrics
        quality = _formation_quality(
            source,
            option["routine"]
        )

        scores.update(quality)

        # Enforce the captain's movement constraint
        if (
            max_moved is not None
            and scores["minimize_dancers_moved"] > max_moved
        ):
            continue

        clean_option = deepcopy(option)

        clean_option["score_breakdown"] = {
            "symmetry_error": scores["symmetry"],
            "moved_dancers": scores["minimize_dancers_moved"],
            "total_displacement": scores["minimize_total_distance"],
            "center_displacement": scores["preserve_center"],
            "shape_distortion": scores["shape_distortion"],
            "spacing_error": scores["spacing_error"],
        }

        # Preserve the captain's requested priority order
        key = tuple(scores[p] for p in priority_order)

        ranked.append((key, clean_option))

    # Sort candidates based on the priority order
    ranked.sort(key=lambda item: item[0])

    return [option for _, option in ranked]


def _without_missing(source, missing):
    """Remove the missing dancer without moving anyone else."""

    candidate = deepcopy(source)

    for f in candidate["formations"]:
        f["dancers"] = [
            p for p in f["dancers"]
            if p["id"] != missing
        ]

    return candidate


def _center_affected_horizontal_rows(source, missing, center_choice):
    """Center affected horizontal rows while preserving their spacing."""

    candidate = _without_missing(source, missing)

    updated = False

    for before, after in zip(
        source["formations"], candidate["formations"]
    ):
        absent = next(
            (
                p for p in before["dancers"]
                if p["id"] == missing
            ),
            None
        )

        if absent is None:
            continue

        # Find dancers in the same horizontal row
        original_row = [
            p for p in before["dancers"]
            if abs(p["y"] - absent["y"]) < 0.15
        ]

        if len(original_row) < 3:
            continue

        remaining_ids = {
            p["id"] for p in original_row
            if p["id"] != missing
        }

        survivors = sorted(
            (
                p for p in after["dancers"]
                if p["id"] in remaining_ids
            ),
            key=lambda p: (p["x"], p["id"])
        )

        if len(survivors) < 2:
            continue

        old_x = sorted(
            p["x"] for p in original_row
        )

        gaps = [
            b - a
            for a, b in zip(old_x, old_x[1:])
        ]

        if (
            not gaps
            or min(gaps) < 0.6
            or max(gaps) - min(gaps) > 0.2 * median(gaps)
        ):
            continue

        spacing = median(gaps)

        # Center around the stage or the original row
        center = (
            source["stage"]["width"] / 2
            if center_choice == "stage"
            else (min(old_x) + max(old_x)) / 2
        )

        # Make sure the new positions stay on stage
        if (
            center - spacing * (len(survivors) - 1) / 2 < 0
            or center + spacing * (len(survivors) - 1) / 2
            > source["stage"]["width"]
        ):
            continue

        for i, p in enumerate(survivors):
            p["x"] = round(
                center
                + (i - (len(survivors) - 1) / 2) * spacing,
                4
            )

        updated = True

    return candidate if updated else None


def _generate_candidates(source, missing):
    """Generate possible repairs using the existing geometric engine."""

    from app.repair import repair

    items = [
        {
            "label": "Fewest changes (remove only)",
            "routine": _without_missing(source, missing)
        }
    ]

    # Generate candidates using the existing repair algorithms
    for preference, label in [
        ("minimize_changes", "Legacy minimize changes"),
        ("preserve_center", "Legacy preserve center"),
    ]:
        old_result = repair(source, missing, preference)

        if old_result.get("valid"):
            items.append({
                "label": label,
                "routine": old_result["routine"]
            })

            # Include alternatives from the manual repair engine
            for alternative in old_result.get("alternatives", []):

                if "routine" in alternative:
                    items.append({
                        "label": alternative.get(
                            "label",
                            "Alternative geometric repair"
                        ),
                        "routine": alternative["routine"]
                    })

    # Generate additional centered formations
    for center_choice in ("stage", "original"):
        variant = _center_affected_horizontal_rows(
            source, missing, center_choice
        )

        if variant is not None:
            items.append({
                "label": f"Center affected rows: {center_choice}",
                "routine": variant
            })

    # Remove duplicate layouts regardless of dancer ordering
    fingerprints = set()
    unique = []

    for option in items:

        # Sort dancers by ID and round coordinates to avoid
        # duplicates caused by ordering or floating-point differences
        coords = tuple(
            tuple(sorted(
                (
                    p["id"],
                    round(p["x"], 5),
                    round(p["y"], 5)
                )
                for p in f["dancers"]
            ))
            for f in option["routine"]["formations"]
        )

        if coords not in fingerprints:
            fingerprints.add(coords)
            unique.append(option)

    return unique


def repair_with_requirements(source, missing, requirements):
    """Return up to three ranked and validated repair options."""

    from app.repair import validate

    req = validate_ai_requirements(requirements)

    ranked = rank_candidates(
        source,
        missing,
        _generate_candidates(source, missing),
        req
    )

    if not ranked:
        raise ValueError("No valid repair satisfies these requirements.")

    # Store the top three valid repair options
    candidates = []

    for i, option in enumerate(ranked[:3]):
        candidates.append({
            "candidate_id": f"candidate-{i + 1}",
            "rank": i + 1,
            "label": option["label"],
            "routine": option["routine"],
            "score_breakdown": option["score_breakdown"],
            "valid": True,
            "errors": [],
        })

    # Use the highest ranked option as the default
    chosen = candidates[0]

    metrics = chosen["score_breakdown"]
    routine = chosen["routine"]
    errors = validate(routine, missing)

    return {
        "routine": routine,
        "valid": not errors,
        "errors": errors,
        "alternatives": [],
        "candidates": candidates,
        "changed_assignments": metrics["moved_dancers"],
        "total_displacement": round(
            metrics["total_displacement"], 4
        ),
        "score_breakdown": metrics,
        "candidate_label": chosen["label"],
        "method": "AI priority-aware validated selection",
        "note": (
            f"Chosen for {req['primary_priority']}; evaluated "
            f"{len(ranked)} valid candidate layout(s). "
            "Transitions and choreography still require captain review."
        ),
    }