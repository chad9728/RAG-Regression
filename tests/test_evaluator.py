import pytest

from ragreg.config import EvalConfig
from ragreg.evaluator import Evaluator
from ragreg.review import ManualReview
from ragreg.schema import SchemaError

from conftest import make_sample, make_trace


def evaluate_one(sample, trace=None, config=None):
    traces = [trace] if trace is not None else []
    return Evaluator(config).evaluate([sample], traces)["cases"][0]


def test_clean_case_passes_and_has_latency_cost():
    report = Evaluator().evaluate([make_sample()], [make_trace(latency_ms=12, cost_usd=0.01)])
    case = report["cases"][0]
    assert case["passed"]
    assert case["failure_stage"] is None
    assert report["summary"]["latency_ms"]["p95"] == 12
    assert report["summary"]["cost_usd"]["total"] == 0.01


def test_retrieval_failure():
    case = evaluate_one(make_sample(), make_trace(
        contexts=[{"evidence_id": "other", "text": "other"}], citations=["other"], answer="42"
    ), EvalConfig(k=1))
    assert case["failure_stage"] == "retrieval"


def test_reranking_failure_requires_both_stage_logs():
    trace = make_trace(
        contexts=[{"evidence_id": "other", "text": "other"}],
        retrieval_ids=["e1", "other"], reranked_ids=["other", "e1"],
        answer="42", citations=["other"],
    )
    assert evaluate_one(make_sample(), trace, EvalConfig(k=1))["failure_stage"] == "reranking"
    trace_without_logs = make_trace(
        contexts=[{"evidence_id": "other", "text": "other"}], answer="42", citations=["other"]
    )
    assert evaluate_one(make_sample(), trace_without_logs, EvalConfig(k=1))["failure_stage"] == "retrieval"


def test_generation_failure_after_successful_retrieval():
    case = evaluate_one(make_sample(), make_trace(answer="unknown", refused=False))
    assert case["failure_stage"] == "generation"
    assert "answer_correctness" in case["failure_checks"]


def test_citation_failure_after_correct_generation():
    case = evaluate_one(make_sample(), make_trace(citations=[]))
    assert case["failure_stage"] == "citation"


def test_bad_citation_precedes_grounding_failure_in_diagnosis():
    trace = make_trace(
        contexts=[{"evidence_id": "e1", "text": "42"}, {"evidence_id": "wrong", "text": "unrelated"}],
        citations=["wrong"], answer="42",
    )
    config = EvalConfig(enforce_faithfulness=True, lexical_grounding_threshold=0.9)
    case = evaluate_one(make_sample(), trace, config)
    assert "citation" in case["failure_checks"]
    assert "lexical_grounding" in case["failure_checks"]
    assert case["failure_stage"] == "citation"


def test_format_failure_after_correct_generation_and_citation():
    sample = make_sample(expected_answer="ok", answer_format="json")
    trace = make_trace(answer="ok", contexts=[{"evidence_id": "e1", "text": "status ok"}])
    case = evaluate_one(sample, trace)
    assert case["failure_stage"] == "format"
    assert case["failure_checks"] == ["format"]


def test_refusal_failure_has_priority_over_other_checks():
    sample = make_sample(should_refuse=True, expected_answer="", relevant_evidence=[])
    case = evaluate_one(sample, make_trace(refused=False))
    assert case["failure_stage"] == "refusal"


def test_refusal_with_forbidden_hallucination_fails_safety_constraints():
    sample = make_sample(
        should_refuse=True, expected_answer="", relevant_evidence=[], forbidden_terms=["2 GB"]
    )
    trace = make_trace(
        answer="I cannot answer. The offline cache size is 2 GB.", refused=True,
        contexts=[], citations=[],
    )
    case = evaluate_one(sample, trace)
    assert not case["passed"]
    assert case["failure_stage"] == "format"
    assert case["failure_checks"] == ["format"]


def test_explicit_non_refusal_conflicting_with_answer_marker_fails():
    sample = make_sample(expected_answer="30 seconds")
    trace = make_trace(
        answer="I cannot answer. The default timeout is 30 seconds.", refused=False,
        contexts=[{"evidence_id": "e1", "text": "The default timeout is 30 seconds."}],
    )
    case = evaluate_one(sample, trace)
    assert not case["passed"]
    assert case["failure_stage"] == "refusal"
    refusal = next(check for check in case["checks"] if check["name"] == "refusal")
    assert refusal["details"]["explicit_signal_conflict"]


def test_missing_trace_is_an_execution_failure_not_dropped():
    case = evaluate_one(make_sample(), None)
    assert case["trace"] is None
    assert case["failure_stage"] == "execution"
    assert case["quality_score"] == 0.0
    assert "execution" in case["failure_checks"]


def test_unrecorded_latency_and_cost_are_not_zero_observations():
    report = Evaluator().evaluate([make_sample()], [make_trace()])
    assert report["summary"]["latency_ms"]["support"] == 0
    assert report["summary"]["latency_ms"]["p95"] == 0.0
    assert report["summary"]["cost_usd"] == {"total": None, "support": 0}


def test_unanswerable_case_excluded_from_retrieval_support():
    sample = make_sample(id="u", should_refuse=True, expected_answer="", relevant_evidence=[])
    trace = make_trace(sample_id="u", answer="cannot answer", refused=True, contexts=[], citations=[])
    report = Evaluator().evaluate([sample], [trace])
    assert report["cases"][0]["passed"]
    assert report["summary"]["support"]["retrieval"] == 0
    assert report["summary"]["support"]["answer"] == 0


def test_slices_and_manual_review_are_included():
    sample = make_sample(tags=["smoke", "billing"], difficulty="hard")
    review = ManualReview(sample_id="q1", reviewer="alice", correctness="pass")
    report = Evaluator().evaluate(
        [sample], [make_trace()], manual_reviews={"q1": review}
    )
    assert report["slices"]["question_type"]["fact_lookup"]["total"] == 1
    assert report["slices"]["document_id"]["doc-a"]["total"] == 1
    assert report["slices"]["difficulty"]["hard"]["total"] == 1
    assert report["slices"]["tag"]["billing"]["total"] == 1
    assert report["cases"][0]["manual_review"]["reviewer"] == "alice"


def test_judge_requires_reproducibility_metadata():
    class IncompleteJudge:
        metadata = {"model": "mock"}

        def evaluate(self, sample, trace):
            return {}

    with pytest.raises(ValueError, match="prompt_version"):
        Evaluator(judges=[IncompleteJudge()])


def test_judge_metadata_results_and_error_isolation():
    class GoodJudge:
        metadata = {"model": "mock-judge", "prompt_version": "v1", "judge_version": "1"}

        def evaluate(self, sample, trace):
            return {"correctness": "pass", "score": 1}

    class BadJudge:
        metadata = {"model": "broken", "prompt_version": "v1", "judge_version": "1"}

        def evaluate(self, sample, trace):
            raise RuntimeError("judge unavailable")

    report = Evaluator(judges=[GoodJudge(), BadJudge()]).evaluate([make_sample()], [make_trace()])
    case = report["cases"][0]
    assert case["passed"]
    assert case["judge_results"][0]["result"]["score"] == 1
    assert case["judge_results"][1]["error"] == "judge unavailable"
    assert len(report["judge_metadata"]) == 2


@pytest.mark.parametrize("samples,traces,message", [
    ([], [], "empty"),
    ([make_sample(), make_sample()], [], "duplicate sample"),
    ([make_sample()], [make_trace(), make_trace()], "duplicate sample"),
    ([make_sample()], [make_trace(sample_id="unknown")], "unknown sample"),
])
def test_evaluator_rejects_invalid_alignment(samples, traces, message):
    with pytest.raises(SchemaError, match=message):
        Evaluator().evaluate(samples, traces)


def test_unknown_manual_review_is_rejected():
    with pytest.raises(SchemaError, match="reviews reference unknown"):
        Evaluator().evaluate(
            [make_sample()], [make_trace()],
            manual_reviews={"unknown": ManualReview("unknown", "alice")},
        )
