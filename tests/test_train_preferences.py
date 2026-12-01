"""RED tests for the agreed offline preference-training CLI.

Run python -m app.train_preferences --input feedback.jsonl --output model.json.
Each JSONL line is one generation with request_id, routine_id and candidates.
Candidates carry candidate_id, score_breakdown and an optional explicit decision.
Compare approved candidates only against explicitly rejected candidates in the
same generation. Unreviewed candidates provide no preference label.

The portable model has version=1, score_direction='lower_is_better', and a
weights mapping for the four existing score_breakdown metrics. A candidate's
cost is the dot product of its metrics and these weights. Training summary
reports comparisons and unique routine IDs used. No repair endpoint changes
or automatic deployment are part of this interface.
"""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FEATURES = {
    'moved_dancers', 'total_displacement', 'symmetry_error', 'center_displacement'
}


def candidate(identifier, moved, symmetry, decision=None):
    result = {
        'candidate_id': identifier,
        'score_breakdown': {
            'moved_dancers': moved, 'total_displacement': 10.0,
            'symmetry_error': symmetry, 'center_displacement': 1.0,
        },
    }
    if decision is not None:
        result['decision'] = decision
    return result


def training_examples(prefer_symmetry=True):
    examples = []
    for index in range(6):
        examples.append({
            'request_id': f'generation-{index}',
            'routine_id': f'routine-{index}',
            'candidates': [
                candidate('symmetric', 5 + index, 0,
                          'approved' if prefer_symmetry else 'rejected'),
                candidate('minimal', 0, 5 + index,
                          'rejected' if prefer_symmetry else 'approved'),
                candidate('unreviewed', 0, 0),
            ],
        })
    return examples


def train(tmp_path, examples, filename='model.json'):
    source = tmp_path / 'feedback.jsonl'
    source.write_text(''.join(json.dumps(item) + '\n' for item in examples))
    output = tmp_path / filename
    run = subprocess.run(
        [sys.executable, '-m', 'app.train_preferences',
         '--input', str(source), '--output', str(output)],
        cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=30,
    )
    return run, output


def cost(model, item):
    return sum(model['weights'][name] * item['score_breakdown'][name]
               for name in FEATURES)


@pytest.mark.parametrize('prefer_symmetry', [True, False])
def test_exported_model_learns_explicit_choices_on_an_unseen_routine(tmp_path, prefer_symmetry):
    run, output = train(tmp_path, training_examples(prefer_symmetry))
    assert run.returncode == 0, run.stderr
    model = json.loads(output.read_text())
    assert model['version'] == 1
    assert model['score_direction'] == 'lower_is_better'
    assert set(model['weights']) == FEATURES
    assert model['training_summary']['comparisons'] == 6
    assert model['training_summary']['routine_count'] == 6

    # These metrics are absent from the training records. Flipping the labels
    # must change the preference, ruling out a fixed symmetry/movement rule.
    symmetric = candidate('held-out-symmetric', 3, 0)
    minimal = candidate('held-out-minimal', 0, 3)
    preferred, rejected = ((symmetric, minimal) if prefer_symmetry
                           else (minimal, symmetric))
    assert cost(model, preferred) < cost(model, rejected)


def test_unreviewed_candidates_do_not_change_the_learned_ranking(tmp_path):
    examples = training_examples()
    first, first_path = train(tmp_path, examples, 'first.json')
    assert first.returncode == 0, first.stderr
    changed = deepcopy(examples)
    for record in changed:
        record['candidates'][2]['score_breakdown']['symmetry_error'] = 1000000
        record['candidates'][2]['score_breakdown']['moved_dancers'] = 1000000
    second, second_path = train(tmp_path, changed, 'second.json')
    assert second.returncode == 0, second.stderr
    first_model = json.loads(first_path.read_text())
    second_model = json.loads(second_path.read_text())
    assert second_model['weights'] == first_model['weights']
    assert second_model['training_summary']['comparisons'] == 6


@pytest.mark.parametrize('examples', [
    [],
    [{'request_id': 'g1', 'routine_id': 'r1', 'candidates': [
        candidate('a', 1, 0, 'approved'), candidate('b', 0, 1),
    ]}],
    [
        {'request_id': 'g1', 'routine_id': 'r1',
         'candidates': [candidate('a', 1, 0, 'approved')]},
        {'request_id': 'g2', 'routine_id': 'r2',
         'candidates': [candidate('b', 0, 1, 'rejected')]},
    ],
])
def test_training_requires_an_explicit_comparison_within_one_generation(tmp_path, examples):
    run, output = train(tmp_path, examples)
    assert run.returncode != 0
    assert 'comparison' in run.stderr.lower(), run.stderr
    assert not output.exists()


@pytest.mark.parametrize('invalid_value', [None, 'many', -1])
def test_invalid_metrics_leave_an_existing_model_intact(tmp_path, invalid_value):
    examples = training_examples()
    examples[0]['candidates'][0]['score_breakdown']['moved_dancers'] = invalid_value
    output = tmp_path / 'model.json'
    original = '{"existing_model": true}\n'
    output.write_text(original)

    run, output = train(tmp_path, examples)

    assert run.returncode != 0
    assert 'metric' in run.stderr.lower(), run.stderr
    assert output.read_text() == original
