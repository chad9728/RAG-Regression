"""Absolute and baseline-relative CI quality gates."""

from __future__ import annotations

from typing import Any

from .config import GateConfig


def check_gates(
    candidate: dict[str, Any],
    gates: GateConfig,
    baseline: dict[str, Any] | None = None,
    new_failure_count: int | None = None,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    candidate_metrics = candidate["summary"]["metrics"]
    for metric, minimum in gates.min_metrics.items():
        actual = candidate_metrics[metric]
        checks.append({
            "name": f"min_metrics.{metric}", "actual": actual, "expected": f">= {minimum}",
            "passed": actual + 1e-12 >= minimum,
        })
    if gates.max_metric_drops:
        if baseline is None:
            raise ValueError("max_metric_drops requires a baseline run")
        baseline_metrics = baseline["summary"]["metrics"]
        for metric, maximum_drop in gates.max_metric_drops.items():
            drop = baseline_metrics[metric] - candidate_metrics[metric]
            checks.append({
                "name": f"max_metric_drops.{metric}", "actual": round(drop, 6),
                "expected": f"<= {maximum_drop}", "passed": drop <= maximum_drop + 1e-12,
            })
    if gates.max_new_failures is not None:
        if new_failure_count is None:
            raise ValueError("max_new_failures requires a baseline comparison")
        checks.append({
            "name": "max_new_failures", "actual": new_failure_count,
            "expected": f"<= {gates.max_new_failures}",
            "passed": new_failure_count <= gates.max_new_failures,
        })
    return {"passed": all(check["passed"] for check in checks), "checks": checks}
