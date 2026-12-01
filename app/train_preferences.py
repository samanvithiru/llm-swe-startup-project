"""Train a linear pairwise preference model from explicitly reviewed candidates.

Usage: python -m app.train_preferences --input feedback.jsonl --output model.json
Lower exported dot-product costs indicate preferred candidates. The model is
an offline artifact for evaluation before any deployment to repair ranking.
"""

import argparse
import json
import math
import os
from pathlib import Path
import tempfile


FEATURES = (
    "moved_dancers", "total_displacement", "symmetry_error", "center_displacement"
)


def read_comparisons(path):
    comparisons = []
    routines = set()
    generations = set()
    with path.open() as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError(f"Line {line_number}: expected a generation object.")
            for field in ("request_id", "routine_id"):
                if not isinstance(record.get(field), str) or not record[field].strip():
                    raise ValueError(f"Line {line_number}: missing {field}.")
            if record["request_id"] in generations:
                raise ValueError("Duplicate request_id. Export one record per generation.")
            generations.add(record["request_id"])
            candidates = record.get("candidates")
            if not isinstance(candidates, list):
                raise ValueError("Each generation needs a candidates list.")
            approved, rejected = [], []
            identifiers = set()
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    raise ValueError("Expected a candidate object.")
                identifier = candidate.get("candidate_id")
                if not isinstance(identifier, str) or not identifier.strip() or identifier in identifiers:
                    raise ValueError("Each generation needs unique candidate IDs.")
                identifiers.add(identifier)
                decision = candidate.get("decision")
                if decision not in (None, "unreviewed", "approved", "rejected"):
                    raise ValueError("Unsupported candidate decision.")
                if decision in (None, "unreviewed"):
                    continue
                metrics = candidate.get("score_breakdown")
                if not isinstance(metrics, dict):
                    raise ValueError("Reviewed candidates need a metric breakdown.")
                values = []
                for feature in FEATURES:
                    value = metrics.get(feature)
                    if (isinstance(value, bool) or not isinstance(value, (int, float))
                            or not math.isfinite(value) or value < 0):
                        raise ValueError(f"Invalid metric {feature} for {identifier}.")
                    values.append(float(value))
                (approved if decision == "approved" else rejected).append(values)
            for preferred in approved:
                for other in rejected:
                    comparisons.append([a - b for a, b in zip(preferred, other)])
            if approved and rejected:
                routines.add(record["routine_id"])
    if not comparisons:
        raise ValueError("No explicit approved/rejected comparison within a generation.")
    return comparisons, len(routines)


def train_model(comparisons, routine_count):
    # Normalize pair differences so stage units cannot dominate the gradient.
    # Only explicit comparisons affect scaling. Export weights in original units.
    scales = [max(1.0, max(abs(pair[i]) for pair in comparisons))
              for i in range(len(FEATURES))]
    normalized = [[value / scale for value, scale in zip(pair, scales)]
                  for pair in comparisons]
    weights = [0.0] * len(FEATURES)
    for _ in range(400):
        gradient = [0.0] * len(FEATURES)
        for pair in normalized:
            margin = sum(weight * value for weight, value in zip(weights, pair))
            probability = 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, margin))))
            for i, value in enumerate(pair):
                gradient[i] += probability * value
        weights = [weight - 0.1 * (change / len(normalized) + 0.01 * weight)
                   for weight, change in zip(weights, gradient)]
    return {
        "version": 1,
        "score_direction": "lower_is_better",
        "weights": {name: weight / scale
                    for name, weight, scale in zip(FEATURES, weights, scales)},
        "training_summary": {
            "comparisons": len(comparisons), "routine_count": routine_count,
        },
    }


def write_model(path, model):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as target:
            temporary_path = Path(target.name)
            json.dump(model, target, indent=2, allow_nan=False)
            target.write("\n")
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("Input and output paths must differ.")
    try:
        comparisons, routine_count = read_comparisons(args.input)
        model = train_model(comparisons, routine_count)
        write_model(args.output, model)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    print(f"Trained on {len(comparisons)} comparisons from {routine_count} routines.")


if __name__ == "__main__":
    main()
