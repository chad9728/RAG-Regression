"""Aligned, per-sample comparison of two evaluation runs."""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

from .config import METRIC_NAMES
from .schema import SchemaError


def compare_runs(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    _validate_run(baseline, "baseline")
    _validate_run(candidate, "candidate")
    for version_field in ("schema_version", "package_version"):
        if baseline.get(version_field) != candidate.get(version_field):
            raise SchemaError(
                f"baseline and candidate use different {version_field}; "
                "re-evaluate both trace sets with one evaluator version"
            )
    baseline_config = baseline.get("config", {})
    candidate_config = candidate.get("config", {})
    evaluation_fields = (
        "k", "answer_match", "token_f1_threshold", "retrieval_recall_threshold",
        "lexical_grounding_threshold", "enforce_faithfulness",
    )
    differences = [
        field for field in evaluation_fields
        if baseline_config.get(field) != candidate_config.get(field)
    ]
    if differences:
        raise SchemaError(
            "baseline and candidate use different evaluation settings: " + ", ".join(differences)
        )
    baseline_hash = baseline.get("source", {}).get("dataset_sha256")
    candidate_hash = candidate.get("source", {}).get("dataset_sha256")
    if baseline_hash and candidate_hash and baseline_hash != candidate_hash:
        raise SchemaError("baseline and candidate use different dataset hashes")
    baseline_cases = {case["sample_id"]: case for case in baseline["cases"]}
    candidate_cases = {case["sample_id"]: case for case in candidate["cases"]}
    if set(baseline_cases) != set(candidate_cases):
        missing_candidate = sorted(set(baseline_cases) - set(candidate_cases))
        missing_baseline = sorted(set(candidate_cases) - set(baseline_cases))
        raise SchemaError(
            f"runs are not aligned; missing in candidate={missing_candidate}, missing in baseline={missing_baseline}"
        )

    groups: dict[str, list[dict[str, Any]]] = {
        "new_failures": [], "fixed": [], "persistent_failures": [], "stable_passes": [],
        "improved": [], "worsened": [],
    }
    for sample_id in sorted(baseline_cases):
        before = baseline_cases[sample_id]
        after = candidate_cases[sample_id]
        before_sample = before.get("sample")
        after_sample = after.get("sample")
        if before_sample is not None and after_sample is not None and before_sample != after_sample:
            raise SchemaError(f"sample '{sample_id}' changed between baseline and candidate")
        delta = after["quality_score"] - before["quality_score"]
        change = {
            "sample_id": sample_id,
            "question": after["question"],
            "question_type": after["question_type"],
            "document_id": after["document_id"],
            "difficulty": after["difficulty"],
            "baseline_passed": before["passed"],
            "candidate_passed": after["passed"],
            "baseline_failure_stage": before["failure_stage"],
            "candidate_failure_stage": after["failure_stage"],
            "baseline_score": before["quality_score"],
            "candidate_score": after["quality_score"],
            "quality_delta": round(delta, 6),
        }
        if before["passed"] and not after["passed"]:
            groups["new_failures"].append(change)
        elif not before["passed"] and after["passed"]:
            groups["fixed"].append(change)
        elif not before["passed"] and not after["passed"]:
            groups["persistent_failures"].append(change)
        else:
            groups["stable_passes"].append(change)
        if delta > 1e-12:
            groups["improved"].append(change)
        elif delta < -1e-12:
            groups["worsened"].append(change)
    baseline_metrics = baseline["summary"]["metrics"]
    candidate_metrics = candidate["summary"]["metrics"]
    metric_deltas = {
        metric: {
            "baseline": baseline_metrics.get(metric, 0.0),
            "candidate": candidate_metrics.get(metric, 0.0),
            "delta": round(candidate_metrics.get(metric, 0.0) - baseline_metrics.get(metric, 0.0), 6),
        }
        for metric in sorted(set(baseline_metrics) | set(candidate_metrics))
    }
    return {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "baseline_run": baseline.get("run_name", "baseline"),
        "candidate_run": candidate.get("run_name", "candidate"),
        "dataset_sha256": candidate_hash or baseline_hash,
        "summary": {
            "total": len(baseline_cases),
            **{f"{name}_count": len(changes) for name, changes in groups.items()},
            "metric_deltas": metric_deltas,
        },
        "changes": groups,
    }


def _validate_run(run: dict[str, Any], name: str) -> None:
    if not isinstance(run, dict) or not isinstance(run.get("cases"), list):
        raise SchemaError(f"{name}: invalid run report; expected an object with cases")
    summary = run.get("summary")
    if not isinstance(summary, dict) or not isinstance(summary.get("metrics"), dict):
        raise SchemaError(f"{name}: invalid run report; missing summary.metrics")
    metrics = summary["metrics"]
    missing_metrics = sorted(METRIC_NAMES - set(metrics))
    if missing_metrics:
        raise SchemaError(f"{name}: missing metric(s): {', '.join(missing_metrics)}")
    if any(
        isinstance(value, bool) or not isinstance(value, (int, float))
        or not math.isfinite(value) or not 0 <= value <= 1
        for value in metrics.values()
    ):
        raise SchemaError(f"{name}: summary metrics must be finite numbers between 0 and 1")
    if not isinstance(run.get("source", {}), dict) or not isinstance(run.get("config", {}), dict):
        raise SchemaError(f"{name}: source and config must be objects")
    for version_field in ("schema_version", "package_version"):
        if not isinstance(run.get(version_field), str) or not run[version_field]:
            raise SchemaError(f"{name}: missing non-empty {version_field}")
    ids: list[str] = []
    required_text = ("sample_id", "question", "question_type", "document_id", "difficulty")
    for index, case in enumerate(run["cases"]):
        if not isinstance(case, dict):
            raise SchemaError(f"{name}: case[{index}] must be an object")
        for field in required_text:
            if not isinstance(case.get(field), str) or not case[field]:
                raise SchemaError(f"{name}: case[{index}] requires non-empty '{field}'")
        if not isinstance(case.get("passed"), bool):
            raise SchemaError(f"{name}: case '{case['sample_id']}' requires boolean passed")
        score = case.get("quality_score")
        if (
            isinstance(score, bool) or not isinstance(score, (int, float))
            or not math.isfinite(score) or not 0 <= score <= 1
        ):
            raise SchemaError(f"{name}: case '{case['sample_id']}' requires quality_score between 0 and 1")
        if not isinstance(case.get("sample"), dict):
            raise SchemaError(f"{name}: case '{case['sample_id']}' requires original sample")
        if case.get("failure_stage") is not None and not isinstance(case.get("failure_stage"), str):
            raise SchemaError(f"{name}: case '{case['sample_id']}' has invalid failure_stage")
        ids.append(case["sample_id"])
    if len(ids) != len(set(ids)):
        raise SchemaError(f"{name}: duplicate case ids")
