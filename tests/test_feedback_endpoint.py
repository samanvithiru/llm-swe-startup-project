"""RED contract tests for POST /api/feedback.

Contract for the first feedback slice:
* Accept request_id, candidate_id, decision (approved/rejected), optional reason.
* Return 201 with feedback_id, the submitted fields, and a UTC created_at.
* Identical retries return 200 and the original record, including its timestamp.
* A different decision for the same request/candidate returns 409. Editing a
  decision is a future feature and should not silently erase training history.
* Store records durably in SQLite at FORMATIONRESCUE_FEEDBACK_DB.

These tests exercise HTTP behavior and restart durability. Candidate existence,
training, authentication, and frontend controls belong to later slices.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timedelta

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Each call starts a fresh application process. Returning the original record
# on a later call therefore requires persistent storage across app lifetimes.
POST_IN_FRESH_PROCESS = r"""
import json
import sys
from fastapi.testclient import TestClient
from app.server import app

with TestClient(app) as client:
    response = client.post('/api/feedback', json=json.load(sys.stdin))
    sys.stdout.write('\nFEEDBACK_RESULT=' + json.dumps({
        'status': response.status_code,
        'body': response.json(),
    }) + '\n')
"""


@pytest.fixture
def post_feedback(tmp_path):
    environment = dict(os.environ)
    environment['FORMATIONRESCUE_FEEDBACK_DB'] = str(tmp_path / 'feedback.sqlite3')

    def post(payload):
        completed = subprocess.run(
            [sys.executable, '-c', POST_IN_FRESH_PROCESS],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            cwd=PROJECT_ROOT,
            env=environment,
            timeout=30,
        )
        assert completed.returncode == 0, completed.stderr
        result_lines = [
            line.removeprefix('FEEDBACK_RESULT=')
            for line in completed.stdout.splitlines()
            if line.startswith('FEEDBACK_RESULT=')
        ]
        assert len(result_lines) == 1, completed.stdout
        return json.loads(result_lines[0])

    return post


def feedback(**changes):
    payload = {
        'request_id': 'generation-001',
        'candidate_id': 'candidate-1',
        'decision': 'approved',
        'reason': 'Preserves the visual shape with fewer changes.',
    }
    return {**payload, **changes}


@pytest.mark.parametrize('decision', ['approved', 'rejected'])
def test_captain_can_record_a_candidate_decision(post_feedback, decision):
    payload = feedback(decision=decision)
    response = post_feedback(payload)

    assert response['status'] == 201, response
    record = response['body']
    for field, value in payload.items():
        assert record[field] == value
    assert isinstance(record['feedback_id'], str) and record['feedback_id']
    timestamp = datetime.fromisoformat(record['created_at'].replace('Z', '+00:00'))
    assert timestamp.utcoffset() == timedelta(0)


def test_reason_is_optional(post_feedback):
    payload = feedback()
    del payload['reason']

    response = post_feedback(payload)

    assert response['status'] == 201, response
    assert response['body']['decision'] == 'approved'
    assert response['body'].get('reason') is None


def test_retry_after_application_restart_returns_the_original_record(post_feedback):
    first = post_feedback(feedback())
    assert first['status'] == 201, first

    retry = post_feedback(feedback())

    assert retry['status'] == 200, retry
    assert retry['body'] == first['body']


def test_conflicting_retry_preserves_the_original_decision(post_feedback):
    original = post_feedback(feedback())
    assert original['status'] == 201, original

    conflict = post_feedback(feedback(decision='rejected'))
    assert conflict['status'] == 409, conflict

    retry = post_feedback(feedback())
    assert retry['status'] == 200, retry
    assert retry['body'] == original['body']


def test_separate_candidates_and_generations_keep_separate_records(post_feedback):
    payloads = [
        feedback(),
        feedback(candidate_id='candidate-2', decision='rejected'),
        feedback(request_id='generation-002'),
    ]
    records = []
    for payload in payloads:
        response = post_feedback(payload)
        assert response['status'] == 201, response
        records.append(response['body'])

    assert len({record['feedback_id'] for record in records}) == 3
    for payload, record in zip(payloads, records):
        retry = post_feedback(payload)
        assert retry['status'] == 200, retry
        assert retry['body'] == record


@pytest.mark.parametrize('changes', [
    {'request_id': ''},
    {'request_id': '   '},
    {'candidate_id': ''},
    {'candidate_id': '   '},
    {'decision': 'unreviewed'},
    {'decision': 'maybe'},
    {'decision': None},
    {'reason': ['too much movement']},
])
def test_invalid_feedback_is_rejected_without_creating_a_record(post_feedback, changes):
    invalid = post_feedback(feedback(**changes))
    assert invalid['status'] == 422, invalid

    valid = post_feedback(feedback())
    assert valid['status'] == 201, valid


@pytest.mark.parametrize('missing_field', ['request_id', 'candidate_id', 'decision'])
def test_required_feedback_fields_cannot_be_omitted(post_feedback, missing_field):
    payload = feedback()
    del payload[missing_field]

    response = post_feedback(payload)

    assert response['status'] == 422, response
