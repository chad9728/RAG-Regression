"""Input schemas and strict, line-friendly validation.

The project deliberately uses dataclasses instead of a validation framework so the
on-disk format stays easy to inspect and the runtime dependency footprint small.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
import re
from typing import Any, Mapping


class SchemaError(ValueError):
    """Raised when an evaluation sample or trace violates the public schema."""


def _require(mapping: Mapping[str, Any], key: str, kind: type, owner: str) -> Any:
    if key not in mapping:
        raise SchemaError(f"{owner}: missing required field '{key}'")
    value = mapping[key]
    if not isinstance(value, kind) or isinstance(value, bool) and kind is not bool:
        raise SchemaError(f"{owner}: '{key}' must be {kind.__name__}")
    return value


def _string(mapping: Mapping[str, Any], key: str, owner: str, default: Any = ...) -> str:
    value = _require(mapping, key, str, owner) if default is ... else mapping.get(key, default)
    if not isinstance(value, str) or not value.strip():
        raise SchemaError(f"{owner}: '{key}' must be a non-empty string")
    return value


def _strings(value: Any, key: str, owner: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
        raise SchemaError(f"{owner}: '{key}' must be a list of non-empty strings")
    if len(set(value)) != len(value):
        raise SchemaError(f"{owner}: '{key}' contains duplicates")
    return tuple(value)


def _unknown(mapping: Mapping[str, Any], allowed: set[str], owner: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise SchemaError(f"{owner}: unknown field(s): {', '.join(unknown)}")


def _json_object(value: Any, key: str, owner: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SchemaError(f"{owner}: '{key}' must be an object")

    def check_keys(item: Any) -> None:
        if isinstance(item, dict):
            for child_key, child in item.items():
                if not isinstance(child_key, str):
                    raise SchemaError(f"{owner}: '{key}' contains a non-string object key")
                check_keys(child)
        elif isinstance(item, (list, tuple)):
            for child in item:
                check_keys(child)

    check_keys(value)
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"{owner}: '{key}' must contain only JSON-compatible values: {exc}") from exc
    return value


def _number(value: Any, key: str, owner: str, minimum: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SchemaError(f"{owner}: '{key}' must be a finite number")
    if value < minimum:
        raise SchemaError(f"{owner}: '{key}' must be >= {minimum}")
    return float(value)


@dataclass(frozen=True, slots=True)
class EvalSample:
    id: str
    question: str
    relevant_evidence: tuple[str, ...]
    expected_answer: str = ""
    question_type: str = "fact_lookup"
    should_refuse: bool = False
    document_id: str = "unknown"
    difficulty: str = "medium"
    tags: tuple[str, ...] = ()
    acceptable_answers: tuple[str, ...] = ()
    required_terms: tuple[str, ...] = ()
    forbidden_terms: tuple[str, ...] = ()
    answer_regex: str | None = None
    answer_format: str = "text"
    max_answer_chars: int | None = None
    citation_required: bool | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], owner: str = "sample") -> "EvalSample":
        if not isinstance(raw, Mapping):
            raise SchemaError(f"{owner}: expected an object")
        allowed = {
            "id", "question", "question_type", "relevant_evidence", "expected_answer",
            "should_refuse", "document_id", "difficulty", "tags", "acceptable_answers",
            "required_terms", "forbidden_terms", "answer_regex", "answer_format",
            "max_answer_chars", "citation_required", "metadata",
        }
        _unknown(raw, allowed, owner)
        sample_id = _string(raw, "id", owner)
        owner = f"sample '{sample_id}'"
        should_refuse = raw.get("should_refuse", False)
        if not isinstance(should_refuse, bool):
            raise SchemaError(f"{owner}: 'should_refuse' must be boolean")
        expected = raw.get("expected_answer", "")
        if not isinstance(expected, str):
            raise SchemaError(f"{owner}: 'expected_answer' must be a string")
        if not should_refuse and not expected.strip():
            raise SchemaError(f"{owner}: answerable samples require 'expected_answer'")
        relevant = _strings(raw.get("relevant_evidence", []), "relevant_evidence", owner)
        if should_refuse and relevant:
            raise SchemaError(f"{owner}: unanswerable samples must not declare relevant evidence")
        answer_format = raw.get("answer_format", "text")
        if not isinstance(answer_format, str) or answer_format not in {"text", "json"}:
            raise SchemaError(f"{owner}: 'answer_format' must be 'text' or 'json'")
        regex = raw.get("answer_regex")
        if regex is not None:
            if not isinstance(regex, str):
                raise SchemaError(f"{owner}: 'answer_regex' must be a string or null")
            try:
                re.compile(regex)
            except re.error as exc:
                raise SchemaError(f"{owner}: invalid 'answer_regex': {exc}") from exc
        max_chars = raw.get("max_answer_chars")
        if max_chars is not None and (
            isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars <= 0
        ):
            raise SchemaError(f"{owner}: 'max_answer_chars' must be a positive integer or null")
        citation_required = raw.get("citation_required")
        if citation_required is not None and not isinstance(citation_required, bool):
            raise SchemaError(f"{owner}: 'citation_required' must be boolean or null")
        if citation_required and not should_refuse and not relevant:
            raise SchemaError(
                f"{owner}: 'citation_required=true' requires at least one relevant evidence ID"
            )
        metadata = _json_object(raw.get("metadata", {}), "metadata", owner)
        return cls(
            id=sample_id,
            question=_string(raw, "question", owner),
            question_type=_string(raw, "question_type", owner, "fact_lookup"),
            relevant_evidence=relevant,
            expected_answer=expected,
            should_refuse=should_refuse,
            document_id=_string(raw, "document_id", owner, "unknown"),
            difficulty=_string(raw, "difficulty", owner, "medium"),
            tags=_strings(raw.get("tags", []), "tags", owner),
            acceptable_answers=_strings(raw.get("acceptable_answers", []), "acceptable_answers", owner),
            required_terms=_strings(raw.get("required_terms", []), "required_terms", owner),
            forbidden_terms=_strings(raw.get("forbidden_terms", []), "forbidden_terms", owner),
            answer_regex=regex,
            answer_format=answer_format,
            max_answer_chars=max_chars,
            citation_required=citation_required,
            metadata=metadata,
        )

    @property
    def answers(self) -> tuple[str, ...]:
        return (self.expected_answer, *self.acceptable_answers)

    @property
    def needs_citation(self) -> bool:
        if self.citation_required is not None:
            return self.citation_required and not self.should_refuse
        return bool(self.relevant_evidence) and not self.should_refuse

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for key in (
            "relevant_evidence", "tags", "acceptable_answers", "required_terms", "forbidden_terms"
        ):
            data[key] = list(data[key])
        return data


@dataclass(frozen=True, slots=True)
class EvidenceContext:
    evidence_id: str
    text: str
    score: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], owner: str) -> "EvidenceContext":
        if not isinstance(raw, Mapping):
            raise SchemaError(f"{owner}: context must be an object")
        _unknown(raw, {"evidence_id", "text", "score", "metadata"}, owner)
        evidence_id = _string(raw, "evidence_id", owner)
        text = raw.get("text", "")
        if not isinstance(text, str) or not text.strip():
            raise SchemaError(f"{owner}: context 'text' must be a non-empty string")
        score = raw.get("score")
        if score is not None:
            score = _number(score, "score", owner, minimum=-math.inf)
        metadata = _json_object(raw.get("metadata", {}), "context metadata", owner)
        return cls(evidence_id, text, score, metadata)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RAGTrace:
    sample_id: str
    answer: str = ""
    contexts: tuple[EvidenceContext, ...] = ()
    citations: tuple[str, ...] = ()
    refused: bool | None = None
    retrieval_ids: tuple[str, ...] | None = None
    reranked_ids: tuple[str, ...] | None = None
    latency_ms: float | None = None
    cost_usd: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], owner: str = "trace") -> "RAGTrace":
        if not isinstance(raw, Mapping):
            raise SchemaError(f"{owner}: expected an object")
        allowed = {
            "sample_id", "answer", "contexts", "citations", "refused", "retrieval_ids",
            "reranked_ids", "latency_ms", "cost_usd", "metadata",
        }
        _unknown(raw, allowed, owner)
        sample_id = _string(raw, "sample_id", owner)
        owner = f"trace '{sample_id}'"
        answer = raw.get("answer", "")
        if not isinstance(answer, str):
            raise SchemaError(f"{owner}: 'answer' must be a string")
        raw_contexts = raw.get("contexts", [])
        if not isinstance(raw_contexts, list):
            raise SchemaError(f"{owner}: 'contexts' must be a list")
        contexts = tuple(
            EvidenceContext.from_dict(item, f"{owner} context[{index}]")
            for index, item in enumerate(raw_contexts)
        )
        context_ids = [context.evidence_id for context in contexts]
        if len(context_ids) != len(set(context_ids)):
            raise SchemaError(f"{owner}: duplicate evidence_id in contexts")
        refused = raw.get("refused")
        if refused is not None and not isinstance(refused, bool):
            raise SchemaError(f"{owner}: 'refused' must be boolean or null")
        retrieval_ids = raw.get("retrieval_ids")
        reranked_ids = raw.get("reranked_ids")
        if retrieval_ids is not None:
            retrieval_ids = _strings(retrieval_ids, "retrieval_ids", owner)
        if reranked_ids is not None:
            reranked_ids = _strings(reranked_ids, "reranked_ids", owner)
        metadata = _json_object(raw.get("metadata", {}), "metadata", owner)
        return cls(
            sample_id=sample_id,
            answer=answer,
            contexts=contexts,
            citations=_strings(raw.get("citations", []), "citations", owner),
            refused=refused,
            retrieval_ids=retrieval_ids,
            reranked_ids=reranked_ids,
            latency_ms=(
                _number(raw["latency_ms"], "latency_ms", owner)
                if raw.get("latency_ms") is not None else None
            ),
            cost_usd=(
                _number(raw["cost_usd"], "cost_usd", owner)
                if raw.get("cost_usd") is not None else None
            ),
            metadata=metadata,
        )

    @property
    def ranked_ids(self) -> tuple[str, ...]:
        """Final ranking used for retrieval metrics."""
        if self.reranked_ids is not None:
            return self.reranked_ids
        return tuple(context.evidence_id for context in self.contexts)

    @property
    def answer_suggests_refusal(self) -> bool:
        answer = self.answer.casefold()
        patterns = (
            "i don't know", "i do not know", "cannot answer", "can't answer",
            "not enough information", "insufficient information", "no relevant information",
            "no information", "does not provide", "does not specify", "not specified",
            "无法回答", "无法确定", "不知道", "信息不足", "没有相关信息", "未提供相关信息",
            "无相关信息", "文档未说明", "文档没有说明", "未说明",
        )
        return any(pattern in answer for pattern in patterns)

    @property
    def effective_refused(self) -> bool:
        if self.refused is not None:
            return self.refused
        return self.answer_suggests_refusal

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sample_id,
            "answer": self.answer,
            "contexts": [context.to_dict() for context in self.contexts],
            "citations": list(self.citations),
            "refused": self.refused,
            "retrieval_ids": list(self.retrieval_ids) if self.retrieval_ids is not None else None,
            "reranked_ids": list(self.reranked_ids) if self.reranked_ids is not None else None,
            "latency_ms": self.latency_ms,
            "cost_usd": self.cost_usd,
            "metadata": dict(self.metadata),
        }
