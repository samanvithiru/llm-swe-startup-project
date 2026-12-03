"""Exercise the training CLI with valid data, malformed exports and I/O failures."""

import json
import runpy
import sys

import pytest


def example():
    return {"request_id": "g1", "routine_id": "r1", "candidates": [
        {"candidate_id": "a", "decision": "approved", "score_breakdown": {
            "moved_dancers": 0, "total_displacement": 0,
            "symmetry_error": 1, "center_displacement": 0,
        }},
        {"candidate_id": "b", "decision": "rejected", "score_breakdown": {
            "moved_dancers": 2, "total_displacement": 3,
            "symmetry_error": 0, "center_displacement": 2,
        }},
        {"candidate_id": "unseen"},
    ]}


def invoke(monkeypatch, source, output):
    monkeypatch.setattr(sys, "argv", ["train_preferences", "--input", str(source), "--output", str(output)])
    runpy.run_module("app.train_preferences", run_name="__main__")


def test_training_cli_exports_a_model_from_explicit_comparisons(tmp_path, monkeypatch, capsys):
    source = tmp_path / "feedback.jsonl"
    source.write_text("\n" + json.dumps(example()) + "\n\n")
    output = tmp_path / "models" / "preferences.json"
    invoke(monkeypatch, source, output)
    model = json.loads(output.read_text())
    assert model["score_direction"] == "lower_is_better"
    assert model["weights"]["moved_dancers"] > 0
    assert model["training_summary"] == {"comparisons": 1, "routine_count": 1}
    assert "Trained on 1 comparisons" in capsys.readouterr().out


@pytest.mark.parametrize("case,message", [
    ("not_object", "generation object"), ("missing_request", "request_id"),
    ("missing_routine", "routine_id"), ("duplicate_generation", "Duplicate request_id"),
    ("bad_candidates", "candidates list"), ("bad_candidate", "candidate object"),
    ("missing_id", "unique candidate IDs"), ("duplicate_id", "unique candidate IDs"),
    ("bad_decision", "Unsupported candidate decision"), ("missing_metrics", "metric breakdown"),
    ("bad_metric", "Invalid metric"), ("no_comparison", "No explicit"),
])
def test_training_cli_rejects_unusable_exports(tmp_path, monkeypatch, capsys, case, message):
    record = example()
    if case == "not_object":
        record = []
    elif case == "missing_request":
        del record["request_id"]
    elif case == "missing_routine":
        record["routine_id"] = " "
    elif case == "bad_candidates":
        record["candidates"] = {}
    elif case == "bad_candidate":
        record["candidates"] = [None]
    elif case == "missing_id":
        del record["candidates"][0]["candidate_id"]
    elif case == "duplicate_id":
        record["candidates"][1]["candidate_id"] = "a"
    elif case == "bad_decision":
        record["candidates"][0]["decision"] = "maybe"
    elif case == "missing_metrics":
        del record["candidates"][0]["score_breakdown"]
    elif case == "bad_metric":
        record["candidates"][0]["score_breakdown"]["moved_dancers"] = True
    elif case == "no_comparison":
        record["candidates"] = []
    source = tmp_path / "feedback.jsonl"
    text = json.dumps(record) + "\n"
    source.write_text(text * (2 if case == "duplicate_generation" else 1))
    output = tmp_path / "model.json"
    with pytest.raises(SystemExit) as exc:
        invoke(monkeypatch, source, output)
    assert exc.value.code == 2
    assert message in capsys.readouterr().err
    assert not output.exists()


def test_training_cli_refuses_to_overwrite_its_input(tmp_path, monkeypatch, capsys):
    source = tmp_path / "feedback.jsonl"
    source.write_text(json.dumps(example()))
    original = source.read_bytes()
    with pytest.raises(SystemExit):
        invoke(monkeypatch, source, source)
    assert "paths must differ" in capsys.readouterr().err
    assert source.read_bytes() == original


@pytest.mark.parametrize("boundary", ["create", "replace"])
def test_training_io_failure_preserves_existing_model_and_cleans_temp_files(tmp_path, monkeypatch, capsys, boundary):
    import os
    import tempfile
    source = tmp_path / "feedback.jsonl"
    source.write_text(json.dumps(example()))
    output = tmp_path / "model.json"
    output.write_text("previous model")

    def unavailable(*args, **kwargs):
        raise OSError("Storage unavailable")

    if boundary == "create":
        monkeypatch.setattr(tempfile, "NamedTemporaryFile", unavailable)
    else:
        monkeypatch.setattr(os, "replace", unavailable)
    with pytest.raises(SystemExit):
        invoke(monkeypatch, source, output)
    assert "Storage unavailable" in capsys.readouterr().err
    assert output.read_text() == "previous model"
    assert {p.name for p in tmp_path.iterdir()} == {"feedback.jsonl", "model.json"}
