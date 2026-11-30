"""Evaluation runner, failure-stage localization, and slice aggregation."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
import json
from datetime import datetime, timezone
from typing import Any, Iterable, Sequence

from . import __version__
from .checks import CheckResult, run_checks
from .config import EvalConfig
from .metrics import percentile, recall_at_k
from .review import Judge, ManualReview
from .schema import EvalSample, RAGTrace, SchemaError


FAILURE_STAGES = ("execution", "refusal", "retrieval", "reranking", "generation", "citation", "format")


@dataclass(slots=True)
class CaseResult:
    sample: EvalSample
    trace: RAGTrace | None
    checks: list[CheckResult]
    failure_stage: str | None
    failure_checks: list[str]
    quality_score: float
    passed: bool
    manual_review: ManualReview | None = None
    judge_results: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sample.id,
            "question": self.sample.question,
            "question_type": self.sample.question_type,
            "document_id": self.sample.document_id,
            "difficulty": self.sample.difficulty,
            "tags": list(self.sample.tags),
            "passed": self.passed,
            "quality_score": round(self.quality_score, 6),
            "failure_stage": self.failure_stage,
            "failure_checks": self.failure_checks,
            "sample": self.sample.to_dict(),
            "trace": self.trace.to_dict() if self.trace else None,
            "checks": [check.to_dict() for check in self.checks],
            "manual_review": self.manual_review.to_dict() if self.manual_review else None,
            "judge_results": self.judge_results,
        }


class Evaluator:
    def __init__(self, config: EvalConfig | None = None, judges: Sequence[Judge] = ()) -> None:
        self.config = config or EvalConfig()
        self.judges = tuple(judges)
        for judge in self.judges:
            if not isinstance(judge, Judge):
                raise TypeError("judges must implement the Judge protocol")
            metadata = judge.metadata
            required = ("model", "prompt_version", "judge_version")
            if not isinstance(metadata, dict) or any(
                not isinstance(metadata.get(key), str) or not metadata[key].strip() for key in required
            ):
                raise ValueError("judge metadata requires non-empty model, prompt_version, and judge_version")
            try:
                json.dumps(metadata, ensure_ascii=False, allow_nan=False, sort_keys=True)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"judge metadata must be JSON-compatible: {exc}") from exc

    def evaluate(
        self,
        samples: Sequence[EvalSample],
        traces: Sequence[RAGTrace],
        run_name: str = "run",
        source: dict[str, Any] | None = None,
        manual_reviews: dict[str, ManualReview] | None = None,
    ) -> dict[str, Any]:
        if not samples:
            raise SchemaError("dataset is empty")
        _validate_unique_ids(samples, traces)
        trace_map = {trace.sample_id: trace for trace in traces}
        sample_ids = {sample.id for sample in samples}
        unknown = sorted(set(trace_map) - sample_ids)
        if unknown:
            raise SchemaError(f"traces reference unknown sample(s): {', '.join(unknown)}")
        reviews = manual_reviews or {}
        unknown_reviews = sorted(set(reviews) - sample_ids)
        if unknown_reviews:
            raise SchemaError(f"reviews reference unknown sample(s): {', '.join(unknown_reviews)}")
        cases = [self._evaluate_case(sample, trace_map.get(sample.id), reviews.get(sample.id)) for sample in samples]
        return {
            "schema_version": "1.0",
            "run_name": run_name,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "package_version": __version__,
            "source": copy.deepcopy(source) if source is not None else {},
            "config": self.config.to_dict(),
            "judge_metadata": [judge.metadata for judge in self.judges],
            "summary": aggregate_cases(cases),
            "slices": slice_cases(cases),
            "cases": [case.to_dict() for case in cases],
        }

    def _evaluate_case(
        self, sample: EvalSample, trace: RAGTrace | None, review: ManualReview | None
    ) -> CaseResult:
        missing = trace is None
        effective_trace = trace or RAGTrace(sample_id=sample.id)
        checks = run_checks(sample, effective_trace, self.config)
        if missing:
            checks.insert(0, CheckResult("execution", "error", 0.0, {"error": "missing trace"}))
        failed = [check.name for check in checks if check.status in {"fail", "error"}]
        stage = diagnose_failure(sample, effective_trace, checks, self.config) if failed else None
        applicable_scores = [
            check.score for check in checks
            if check.score is not None and check.status != "not_applicable"
        ]
        quality = (
            0.0 if missing else
            sum(applicable_scores) / len(applicable_scores) if applicable_scores else 0.0
        )
        judge_results: list[dict[str, Any]] = []
        if trace is not None:
            for judge in self.judges:
                try:
                    result = judge.evaluate(sample, trace)
                    if not isinstance(result, dict):
                        result = dict(result)
                    json.dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True)
                    judge_results.append({"metadata": judge.metadata, "result": result, "error": None})
                except Exception as exc:  # Judge isolation: retain error, never hide it or alter rule checks.
                    judge_results.append({"metadata": judge.metadata, "result": None, "error": str(exc)})
        return CaseResult(
            sample=sample,
            trace=trace,
            checks=checks,
            failure_stage=stage,
            failure_checks=failed,
            quality_score=quality,
            passed=not failed,
            manual_review=review,
            judge_results=judge_results,
        )


def _validate_unique_ids(samples: Sequence[EvalSample], traces: Sequence[RAGTrace]) -> None:
    sample_ids = [sample.id for sample in samples]
    trace_ids = [trace.sample_id for trace in traces]
    if len(sample_ids) != len(set(sample_ids)):
        raise SchemaError("dataset contains duplicate sample ids")
    if len(trace_ids) != len(set(trace_ids)):
        raise SchemaError("traces contain duplicate sample ids")


def diagnose_failure(
    sample: EvalSample, trace: RAGTrace, checks: Iterable[CheckResult], config: EvalConfig
) -> str | None:
    check_map = {check.name: check for check in checks}
    failed = {name for name, check in check_map.items() if check.status in {"fail", "error"}}
    if "execution" in failed:
        return "execution"
    if "refusal" in failed:
        return "refusal"
    if "retrieval" in failed:
        # Reranking is diagnosable only when both ordered stage outputs were logged.
        if trace.retrieval_ids is not None and trace.reranked_ids is not None:
            before = recall_at_k(trace.retrieval_ids, sample.relevant_evidence, config.k)
            if before >= config.retrieval_recall_threshold:
                return "reranking"
        return "retrieval"
    if "answer_correctness" in failed:
        return "generation"
    if "citation" in failed:
        return "citation"
    if "lexical_grounding" in failed:
        return "generation"
    if "format" in failed:
        return "format"
    return None


def _check(case: CaseResult, name: str) -> CheckResult | None:
    return next((check for check in case.checks if check.name == name), None)


def _mean(values: Iterable[float]) -> float:
    materialized = list(values)
    return sum(materialized) / len(materialized) if materialized else 0.0


def aggregate_cases(cases: Sequence[CaseResult]) -> dict[str, Any]:
    total = len(cases)
    retrieval_cases = [case for case in cases if case.sample.relevant_evidence]
    answer_cases = [case for case in cases if not case.sample.should_refuse]
    citation_cases = [case for case in cases if case.sample.needs_citation]
    format_cases = [case for case in cases if _check(case, "format") and _check(case, "format").status != "not_applicable"]
    grounding_cases = [case for case in cases if _check(case, "lexical_grounding") and _check(case, "lexical_grounding").score is not None]

    def retrieval_value(case: CaseResult, metric: str) -> float:
        check = _check(case, "retrieval")
        return float(check.details.get(metric, 0.0)) if check else 0.0

    def pass_fraction(group: Sequence[CaseResult], check_name: str) -> float:
        return _mean(
            float(_check(case, check_name) is not None and _check(case, check_name).status == "pass")
            for case in group
        )

    latencies = [
        case.trace.latency_ms for case in cases
        if case.trace is not None and case.trace.latency_ms is not None
    ]
    costs = [
        case.trace.cost_usd for case in cases
        if case.trace is not None and case.trace.cost_usd is not None
    ]
    failure_stages = {stage: 0 for stage in FAILURE_STAGES}
    failure_stages["none"] = 0
    for case in cases:
        failure_stages[case.failure_stage or "none"] += 1
    metrics = {
        "pass_rate": _mean(float(case.passed) for case in cases),
        "recall_at_k": _mean(retrieval_value(case, "recall_at_k") for case in retrieval_cases),
        "mrr": _mean(retrieval_value(case, "mrr_at_k") for case in retrieval_cases),
        "ndcg_at_k": _mean(retrieval_value(case, "ndcg_at_k") for case in retrieval_cases),
        "answer_accuracy": pass_fraction(answer_cases, "answer_correctness"),
        "citation_accuracy": pass_fraction(citation_cases, "citation"),
        "refusal_accuracy": pass_fraction(list(cases), "refusal"),
        "format_pass_rate": pass_fraction(format_cases, "format"),
        "lexical_grounding": _mean(
            float(_check(case, "lexical_grounding").score) for case in grounding_cases
        ),
    }
    return {
        "total": total,
        "passed": sum(case.passed for case in cases),
        "failed": sum(not case.passed for case in cases),
        "metrics": {name: round(value, 6) for name, value in metrics.items()},
        "support": {
            "retrieval": len(retrieval_cases),
            "answer": len(answer_cases),
            "citation": len(citation_cases),
            "format": len(format_cases),
            "lexical_grounding": len(grounding_cases),
        },
        "failure_stages": failure_stages,
        "latency_ms": {
            "p50": round(percentile(latencies, 0.50), 3),
            "p95": round(percentile(latencies, 0.95), 3),
            "mean": round(_mean(latencies), 3),
            "support": len(latencies),
        },
        "cost_usd": {
            "total": round(sum(costs), 8) if costs else None,
            "support": len(costs),
        },
    }


def slice_cases(cases: Sequence[CaseResult]) -> dict[str, dict[str, Any]]:
    slices: dict[str, dict[str, Any]] = {}
    for field_name in ("question_type", "document_id", "difficulty"):
        values = sorted({str(getattr(case.sample, field_name)) for case in cases})
        slices[field_name] = {
            value: aggregate_cases([case for case in cases if str(getattr(case.sample, field_name)) == value])
            for value in values
        }
    tags = sorted({tag for case in cases for tag in case.sample.tags})
    slices["tag"] = {
        tag: aggregate_cases([case for case in cases if tag in case.sample.tags]) for tag in tags
    }
    return slices
