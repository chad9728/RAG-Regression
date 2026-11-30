from ragreg.compare import compare_runs
from ragreg.evaluator import Evaluator
from ragreg.report import render_comparison_report, render_run_report
from ragreg.schema import SchemaError

import pytest

from conftest import make_sample, make_trace


def make_runs():
    samples = [
        make_sample(id="q1"),
        make_sample(id="q2"),
        make_sample(id="q3"),
    ]
    baseline_traces = [
        make_trace(sample_id="q1"),
        make_trace(sample_id="q2", answer="wrong"),
        make_trace(sample_id="q3", answer="wrong"),
    ]
    candidate_traces = [
        make_trace(sample_id="q2"),
        make_trace(sample_id="q3", answer="wrong"),
    ]
    source = {"dataset_sha256": "abc"}
    baseline = Evaluator().evaluate(samples, baseline_traces, "base", source)
    candidate = Evaluator().evaluate(samples, candidate_traces, "cand", source)
    return baseline, candidate


def test_comparison_transitions_and_alignment():
    baseline, candidate = make_runs()
    result = compare_runs(baseline, candidate)
    assert result["summary"]["new_failures_count"] == 1
    assert result["summary"]["fixed_count"] == 1
    assert result["summary"]["persistent_failures_count"] == 1
    assert result["summary"]["stable_passes_count"] == 0
    assert result["changes"]["new_failures"][0]["sample_id"] == "q1"
    assert result["changes"]["new_failures"][0]["candidate_failure_stage"] == "execution"
    assert result["changes"]["fixed"][0]["sample_id"] == "q2"
    assert "pass_rate" in result["summary"]["metric_deltas"]


@pytest.mark.parametrize("field,value", [("schema_version", "2.0"), ("package_version", "0.2.0")])
def test_comparison_rejects_different_evaluator_versions(field, value):
    baseline, candidate = make_runs()
    candidate[field] = value
    with pytest.raises(SchemaError, match="re-evaluate both"):
        compare_runs(baseline, candidate)


def test_comparison_rejects_different_evaluation_settings():
    baseline, candidate = make_runs()
    candidate["config"]["k"] = 99
    with pytest.raises(SchemaError, match="different evaluation settings"):
        compare_runs(baseline, candidate)


def test_comparison_rejects_different_dataset_hash():
    baseline, candidate = make_runs()
    candidate["source"]["dataset_sha256"] = "different"
    with pytest.raises(SchemaError, match="different dataset hashes"):
        compare_runs(baseline, candidate)


def test_comparison_rejects_changed_sample_content_without_matching_identity():
    baseline, candidate = make_runs()
    candidate["source"].clear()
    candidate["cases"][0]["sample"]["question"] = "A different question"
    with pytest.raises(SchemaError, match="changed between"):
        compare_runs(baseline, candidate)


@pytest.mark.parametrize("field", ["quality_score", "sample", "passed"])
def test_comparison_rejects_malformed_case(field):
    baseline, candidate = make_runs()
    candidate["cases"][0].pop(field)
    with pytest.raises(SchemaError, match="case"):
        compare_runs(baseline, candidate)


def test_comparison_rejects_unaligned_cases():
    baseline, candidate = make_runs()
    candidate["cases"].pop()
    with pytest.raises(SchemaError, match="not aligned"):
        compare_runs(baseline, candidate)


def test_html_reports_are_self_contained_and_escape_content():
    sample = make_sample(question="<script>alert('xss')</script>")
    trace = make_trace(contexts=[{"evidence_id": "e1", "text": "unique-evidence-body 42"}])
    run = Evaluator().evaluate([sample], [trace])
    page = render_run_report(run)
    assert "unique-evidence-body" in page
    assert "<script>alert('xss')</script>" not in page
    assert "&lt;script&gt;" in page
    assert "https://" not in page
    baseline, candidate = make_runs()
    comparison = compare_runs(baseline, candidate)
    comparison_page = render_comparison_report(comparison)
    assert "新增失败" in comparison_page
    assert "持续失败" in comparison_page
