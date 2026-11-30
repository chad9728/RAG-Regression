"""Human review import and optional LLM judge protocol.

Reviews are attached to cases for audit; they never silently replace deterministic
checks or CI gate results.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any, Mapping, Protocol, runtime_checkable

from .schema import EvalSample, RAGTrace, SchemaError


@dataclass(frozen=True, slots=True)
class ManualReview:
    sample_id: str
    reviewer: str
    correctness: str = "uncertain"
    faithfulness: str = "uncertain"
    citation_accuracy: str = "uncertain"
    notes: str = ""

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], owner: str) -> "ManualReview":
        if not isinstance(raw, Mapping):
            raise SchemaError(f"{owner}: review must be an object")
        # Display-only template fields are accepted so a generated template can be
        # filled in and loaded without deleting its question/answer context.
        allowed = {
            "sample_id", "reviewer", "correctness", "faithfulness", "citation_accuracy", "notes",
            "question", "expected_answer", "answer", "retrieved_ids", "citations",
        }
        unknown = sorted(set(raw) - allowed)
        if unknown:
            raise SchemaError(f"{owner}: unknown review field(s): {', '.join(unknown)}")
        sample_id = raw.get("sample_id")
        reviewer = raw.get("reviewer")
        if not isinstance(sample_id, str) or not sample_id.strip():
            raise SchemaError(f"{owner}: 'sample_id' must be a non-empty string")
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise SchemaError(f"{owner}: 'reviewer' must be a non-empty string")
        values: dict[str, str] = {}
        for field in ("correctness", "faithfulness", "citation_accuracy"):
            value = raw.get(field, "uncertain")
            if value not in {"pass", "fail", "uncertain", "not_applicable"}:
                raise SchemaError(f"{owner}: '{field}' has invalid verdict '{value}'")
            values[field] = value
        notes = raw.get("notes", "")
        if not isinstance(notes, str):
            raise SchemaError(f"{owner}: 'notes' must be a string")
        return cls(sample_id, reviewer, **values, notes=notes)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@runtime_checkable
class Judge(Protocol):
    """A user-supplied deterministic or LLM judge.

    Implementations should return JSON-serializable scores/verdicts. Metadata must
    identify model, prompt and implementation versions for reproducibility.
    """

    @property
    def metadata(self) -> dict[str, Any]: ...

    def evaluate(self, sample: EvalSample, trace: RAGTrace) -> Mapping[str, Any]: ...


def load_manual_reviews(path: str | Path) -> dict[str, ManualReview]:
    source = Path(path)
    reviews: dict[str, ManualReview] = {}
    try:
        lines = source.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise SchemaError(f"cannot read manual reviews '{source}': {exc}") from exc
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        owner = f"{source}:{line_number}"
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SchemaError(f"{owner}: invalid JSON: {exc.msg}") from exc
        review = ManualReview.from_dict(raw, owner)
        if review.sample_id in reviews:
            raise SchemaError(f"{owner}: duplicate review for '{review.sample_id}'")
        reviews[review.sample_id] = review
    return reviews


def manual_review_template(samples: list[EvalSample], traces: list[RAGTrace]) -> str:
    trace_map = {trace.sample_id: trace for trace in traces}
    lines: list[str] = []
    for sample in samples:
        trace = trace_map.get(sample.id)
        record = {
            "sample_id": sample.id,
            "question": sample.question,
            "expected_answer": sample.expected_answer,
            "answer": trace.answer if trace else "",
            "retrieved_ids": list(trace.ranked_ids) if trace else [],
            "citations": list(trace.citations) if trace else [],
            "reviewer": "TODO",
            "correctness": "uncertain",
            "faithfulness": "uncertain",
            "citation_accuracy": "uncertain",
            "notes": "",
        }
        lines.append(json.dumps(record, ensure_ascii=False))
    return "\n".join(lines) + "\n"
