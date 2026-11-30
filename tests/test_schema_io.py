import json

import pytest

from ragreg.io import file_sha256, load_dataset, load_traces
from ragreg.review import load_manual_reviews, manual_review_template
from ragreg.schema import EvalSample, RAGTrace, SchemaError

from conftest import make_sample, make_trace


def test_sample_defaults_and_answer_alternatives():
    sample = make_sample(acceptable_answers=["forty-two", "42.0"])
    assert sample.question_type == "fact_lookup"
    assert sample.answers == ("42", "forty-two", "42.0")
    assert sample.needs_citation


def test_unanswerable_sample_has_no_retrieval_or_citation_requirement():
    sample = make_sample(
        id="none", should_refuse=True, relevant_evidence=[], expected_answer=""
    )
    assert not sample.needs_citation


@pytest.mark.parametrize(
    "override, message",
    [
        ({"unknown": 1}, "unknown field"),
        ({"expected_answer": ""}, "require 'expected_answer'"),
        ({"should_refuse": True}, "must not declare relevant evidence"),
        ({"answer_format": "xml"}, "answer_format"),
        ({"answer_format": []}, "answer_format"),
        ({"answer_regex": "["}, "invalid 'answer_regex'"),
        ({"max_answer_chars": 0}, "max_answer_chars"),
        ({"relevant_evidence": ["e1", "e1"]}, "duplicates"),
        ({"relevant_evidence": [], "citation_required": True}, "requires at least one"),
    ],
)
def test_sample_validation_errors(override, message):
    with pytest.raises(SchemaError, match=message):
        make_sample(**override)


def test_trace_ranking_and_refusal_fallback():
    trace = make_trace(
        contexts=[{"evidence_id": "e2", "text": "other"}],
        retrieval_ids=["e1", "e2"], reranked_ids=["e2", "e1"], refused=None,
        answer="I do not know",
    )
    assert trace.ranked_ids == ("e2", "e1")
    assert RAGTrace.from_dict(trace.to_dict()).to_dict() == trace.to_dict()
    assert EvalSample.from_dict(make_sample().to_dict()).id == "q1"
    assert trace.effective_refused
    assert make_trace(refused=None, answer="不知道").effective_refused
    assert not make_trace(refused=False, answer="不知道").effective_refused


def test_metadata_must_be_json_compatible():
    with pytest.raises(SchemaError, match="JSON-compatible"):
        make_sample(metadata={"not_json": object()})
    with pytest.raises(SchemaError, match="JSON-compatible"):
        make_trace(metadata={"not_json": float("nan")})
    with pytest.raises(SchemaError, match="non-string object key"):
        make_sample(metadata={"text": 1, 2: "mixed keys"})
    with pytest.raises(SchemaError, match="non-string object key"):
        make_trace(metadata={"nested": [{3: "not-json-object-key"}]})


def test_trace_rejects_duplicate_context_ids():
    with pytest.raises(SchemaError, match="duplicate evidence_id"):
        make_trace(contexts=[
            {"evidence_id": "e1", "text": "a"}, {"evidence_id": "e1", "text": "b"}
        ])


def test_jsonl_error_reports_line(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text('{"id": "ok"}\nnot-json\n', encoding="utf-8")
    with pytest.raises(SchemaError, match=r"bad\.jsonl:2"):
        load_dataset(path)


def test_yaml_roundtrip_and_hash(tmp_path):
    dataset = tmp_path / "data.yaml"
    dataset.write_text(
        "samples:\n  - id: q1\n    question: Question?\n    relevant_evidence: [e1]\n    expected_answer: '42'\n",
        encoding="utf-8",
    )
    traces = tmp_path / "traces.yaml"
    traces.write_text(
        "traces:\n  - sample_id: q1\n    answer: '42'\n    contexts:\n      - evidence_id: e1\n        text: '42'\n",
        encoding="utf-8",
    )
    assert load_dataset(dataset)[0].id == "q1"
    assert load_traces(traces)[0].sample_id == "q1"
    assert len(file_sha256(dataset)) == 64


def test_duplicate_ids_are_rejected(tmp_path):
    path = tmp_path / "duplicates.jsonl"
    sample = {"id": "q1", "question": "Q", "relevant_evidence": [], "expected_answer": "A"}
    path.write_text(json.dumps(sample) + "\n" + json.dumps(sample) + "\n", encoding="utf-8")
    with pytest.raises(SchemaError, match="duplicate sample id"):
        load_dataset(path)


def test_manual_template_can_be_filled_and_loaded(tmp_path):
    sample = make_sample()
    trace = make_trace()
    path = tmp_path / "reviews.jsonl"
    content = manual_review_template([sample], [trace])
    record = json.loads(content)
    record["reviewer"] = "alice"
    record["correctness"] = "pass"
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")
    review = load_manual_reviews(path)["q1"]
    assert review.reviewer == "alice"
    assert review.correctness == "pass"
    assert review.faithfulness == "uncertain"


def test_manual_review_rejects_bad_verdict(tmp_path):
    path = tmp_path / "reviews.jsonl"
    path.write_text('{"sample_id":"q1","reviewer":"a","correctness":"yes"}\n', encoding="utf-8")
    with pytest.raises(SchemaError, match="invalid verdict"):
        load_manual_reviews(path)
