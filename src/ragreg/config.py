"""Experiment configuration and CI gate validation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from pathlib import Path
from typing import Any, Mapping

import yaml

from .schema import SchemaError


METRIC_NAMES = {
    "pass_rate", "recall_at_k", "mrr", "ndcg_at_k", "answer_accuracy",
    "citation_accuracy", "refusal_accuracy", "format_pass_rate", "lexical_grounding",
}


@dataclass(frozen=True, slots=True)
class GateConfig:
    min_metrics: dict[str, float] = field(default_factory=dict)
    max_metric_drops: dict[str, float] = field(default_factory=dict)
    max_new_failures: int | None = None


@dataclass(frozen=True, slots=True)
class EvalConfig:
    k: int = 5
    answer_match: str = "contains"
    token_f1_threshold: float = 0.65
    retrieval_recall_threshold: float = 1.0
    lexical_grounding_threshold: float = 0.5
    enforce_faithfulness: bool = False
    gates: GateConfig = field(default_factory=GateConfig)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "EvalConfig":
        if not isinstance(raw, Mapping):
            raise SchemaError("config: expected an object")
        allowed = {
            "k", "answer_match", "token_f1_threshold", "retrieval_recall_threshold",
            "lexical_grounding_threshold", "enforce_faithfulness", "gates",
        }
        unknown = sorted(set(raw) - allowed)
        if unknown:
            raise SchemaError(f"config: unknown field(s): {', '.join(unknown)}")
        k = raw.get("k", 5)
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise SchemaError("config: 'k' must be a positive integer")
        answer_match = raw.get("answer_match", "contains")
        if not isinstance(answer_match, str) or answer_match not in {"exact", "contains", "token_f1"}:
            raise SchemaError("config: 'answer_match' must be exact, contains, or token_f1")
        thresholds: dict[str, float] = {}
        for name in (
            "token_f1_threshold", "retrieval_recall_threshold", "lexical_grounding_threshold"
        ):
            value = raw.get(name, {
                "token_f1_threshold": 0.65,
                "retrieval_recall_threshold": 1.0,
                "lexical_grounding_threshold": 0.5,
            }[name])
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise SchemaError(f"config: '{name}' must be between 0 and 1")
            thresholds[name] = float(value)
        enforce = raw.get("enforce_faithfulness", False)
        if not isinstance(enforce, bool):
            raise SchemaError("config: 'enforce_faithfulness' must be boolean")
        gates = _parse_gates(raw.get("gates", {}))
        return cls(
            k=k,
            answer_match=answer_match,
            token_f1_threshold=thresholds["token_f1_threshold"],
            retrieval_recall_threshold=thresholds["retrieval_recall_threshold"],
            lexical_grounding_threshold=thresholds["lexical_grounding_threshold"],
            enforce_faithfulness=enforce,
            gates=gates,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _metric_map(raw: Any, name: str) -> dict[str, float]:
    if not isinstance(raw, dict):
        raise SchemaError(f"config: '{name}' must be an object")
    result: dict[str, float] = {}
    for metric, value in raw.items():
        if metric not in METRIC_NAMES:
            raise SchemaError(f"config: unknown metric '{metric}' in '{name}'")
        if (
            isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value < 0
        ):
            raise SchemaError(f"config: '{name}.{metric}' must be a non-negative number")
        result[metric] = float(value)
    return result


def _parse_gates(raw: Any) -> GateConfig:
    if not isinstance(raw, dict):
        raise SchemaError("config: 'gates' must be an object")
    unknown = sorted(set(raw) - {"min_metrics", "max_metric_drops", "max_new_failures"})
    if unknown:
        raise SchemaError(f"config: unknown gate field(s): {', '.join(unknown)}")
    max_new = raw.get("max_new_failures")
    if max_new is not None and (
        isinstance(max_new, bool) or not isinstance(max_new, int) or max_new < 0
    ):
        raise SchemaError("config: 'gates.max_new_failures' must be a non-negative integer or null")
    return GateConfig(
        min_metrics=_metric_map(raw.get("min_metrics", {}), "gates.min_metrics"),
        max_metric_drops=_metric_map(raw.get("max_metric_drops", {}), "gates.max_metric_drops"),
        max_new_failures=max_new,
    )


def load_config(path: str | Path | None = None) -> EvalConfig:
    if path is None:
        return EvalConfig()
    config_path = Path(path)
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise SchemaError(f"cannot read config '{config_path}': {exc}") from exc
    return EvalConfig.from_dict(raw)
