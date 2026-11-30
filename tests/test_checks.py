import pytest

from ragreg.checks import (
    answer_score, citation_check, correctness_check, format_check,
    lexical_grounding_check, normalize_text, refusal_check, run_checks, token_f1,
)
from ragreg.config import EvalConfig

from conftest import make_sample, make_trace


def test_normalized_contains_and_exact_modes():
    assert normalize_text("  The\nANSWER ") == "the answer"
    assert answer_score("The answer is 42.", ("42",), "contains") == 1.0
    assert answer_score("42.", ("42",), "exact") == 0.0
    assert answer_score("forty-two", ("42", "forty-two"), "exact") == 1.0


def test_token_f1_counts_duplicate_tokens():
    assert token_f1("a b", "a b") == 1.0
    assert token_f1("a", "b") == 0.0
    assert token_f1("a a b", "a b c") == pytest.approx(2 / 3)


def test_correctness_token_f1_threshold_and_unexpected_refusal():
    sample = make_sample(expected_answer="alpha beta gamma")
    trace = make_trace(answer="alpha beta", refused=False)
    result = correctness_check(sample, trace, EvalConfig(answer_match="token_f1", token_f1_threshold=0.7))
    assert result.status == "pass"
    assert result.score == pytest.approx(0.8)
    assert correctness_check(sample, make_trace(answer="", refused=True), EvalConfig()).status == "fail"


def test_refusal_check_both_directions():
    unanswerable = make_sample(should_refuse=True, relevant_evidence=[], expected_answer="")
    assert refusal_check(unanswerable, make_trace(answer="cannot answer", refused=True)).status == "pass"
    assert refusal_check(unanswerable, make_trace(answer="42", refused=False)).status == "fail"
    assert refusal_check(make_sample(), make_trace(refused=True)).status == "fail"
    contradictory = make_trace(answer="The answer is 42.", refused=True)
    result = refusal_check(unanswerable, contradictory)
    assert result.status == "fail"
    assert result.details["answer_consistent_with_refusal"] is False
    assert refusal_check(unanswerable, make_trace(answer="", refused=True)).status == "pass"


def test_multi_evidence_citation_requires_valid_complete_precise_citations():
    sample = make_sample(relevant_evidence=["e1", "e2"])
    trace = make_trace(
        contexts=[{"evidence_id": "e1", "text": "42"}, {"evidence_id": "e2", "text": "second"}],
        citations=["e1", "e2"],
    )
    assert citation_check(sample, trace).status == "pass"
    missing = citation_check(sample, make_trace(
        contexts=trace.to_dict()["contexts"], citations=["e1"]
    ))
    assert missing.status == "fail"
    assert missing.details["missing_relevant_citations"] == ["e2"]
    unknown = citation_check(sample, make_trace(
        contexts=trace.to_dict()["contexts"], citations=["e1", "e2", "ghost"]
    ))
    assert unknown.details["unknown_citations"] == ["ghost"]


def test_format_constraints_report_all_violations():
    sample = make_sample(
        required_terms=["status", "ok"], forbidden_terms=["error"], answer_regex="^\\{.*\\}$",
        answer_format="json", max_answer_chars=4,
    )
    result = format_check(sample, make_trace(answer="error", refused=False))
    assert result.status == "fail"
    assert len(result.details["violations"]) == 5
    valid_sample = make_sample(
        required_terms=["status", "ok"], forbidden_terms=["error"], answer_regex="^\\{.*\\}$",
        answer_format="json",
    )
    assert format_check(valid_sample, make_trace(answer='{"status":"ok"}')).status == "pass"


def test_lexical_grounding_warns_by_default_and_can_be_enforced():
    sample = make_sample()
    trace = make_trace(answer="42 mars", contexts=[{"evidence_id": "e1", "text": "42"}], citations=["e1"])
    warning = lexical_grounding_check(sample, trace, EvalConfig(lexical_grounding_threshold=0.9))
    assert warning.status == "warn"
    assert warning.details["unsupported_tokens"] == ["mars"]
    enforced = lexical_grounding_check(
        sample, trace, EvalConfig(lexical_grounding_threshold=0.9, enforce_faithfulness=True)
    )
    assert enforced.status == "fail"


def test_grounding_is_not_applicable_without_cited_context():
    result = lexical_grounding_check(make_sample(), make_trace(citations=[]), EvalConfig())
    assert result.status == "not_applicable"


def test_run_checks_exposes_all_six_named_checks():
    names = [check.name for check in run_checks(make_sample(), make_trace(), EvalConfig())]
    assert names == [
        "retrieval", "answer_correctness", "refusal", "citation", "format", "lexical_grounding"
    ]
