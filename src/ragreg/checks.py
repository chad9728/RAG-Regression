"""Deterministic answer, refusal, citation, format, and grounding checks."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import json
import re
import unicodedata
from typing import Any

from .config import EvalConfig
from .metrics import ndcg_at_k, recall_at_k, reciprocal_rank_at_k
from .schema import EvalSample, RAGTrace


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    status: str
    score: float | None
    details: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(value.split())


_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u3400-\u9fff]")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is",
    "it", "of", "on", "or", "that", "the", "this", "to", "was", "were", "what",
    "when", "where", "which", "with", "according", "context", "document", "answer",
}


def tokenize(value: str, remove_stopwords: bool = False) -> list[str]:
    tokens = _TOKEN_RE.findall(unicodedata.normalize("NFKC", value).casefold())
    return [token for token in tokens if not remove_stopwords or token not in _STOPWORDS]


def token_f1(prediction: str, reference: str) -> float:
    predicted = Counter(tokenize(prediction))
    expected = Counter(tokenize(reference))
    if not predicted and not expected:
        return 1.0
    if not predicted or not expected:
        return 0.0
    overlap = sum((predicted & expected).values())
    if overlap == 0:
        return 0.0
    precision = overlap / sum(predicted.values())
    recall = overlap / sum(expected.values())
    return 2 * precision * recall / (precision + recall)


def answer_score(answer: str, references: tuple[str, ...], mode: str) -> float:
    normalized_answer = normalize_text(answer)
    scores: list[float] = []
    for reference in references:
        normalized_reference = normalize_text(reference)
        if mode == "exact":
            scores.append(float(normalized_answer == normalized_reference))
        elif mode == "contains":
            scores.append(float(bool(normalized_reference) and normalized_reference in normalized_answer))
        elif mode == "token_f1":
            scores.append(token_f1(answer, reference))
        else:
            raise ValueError(f"unknown answer match mode: {mode}")
    return max(scores, default=0.0)


def retrieval_check(sample: EvalSample, trace: RAGTrace, config: EvalConfig) -> CheckResult:
    if not sample.relevant_evidence:
        return CheckResult("retrieval", "not_applicable", None, {"reason": "no relevant evidence"})
    ranked = trace.ranked_ids
    recall = recall_at_k(ranked, sample.relevant_evidence, config.k)
    threshold = config.retrieval_recall_threshold
    details = {
        "k": config.k,
        "ranked_ids": list(ranked),
        "relevant_evidence": list(sample.relevant_evidence),
        "recall_at_k": recall,
        "mrr_at_k": reciprocal_rank_at_k(ranked, sample.relevant_evidence, config.k),
        "ndcg_at_k": ndcg_at_k(ranked, sample.relevant_evidence, config.k),
        "threshold": threshold,
    }
    return CheckResult("retrieval", "pass" if recall >= threshold else "fail", recall, details)


def correctness_check(sample: EvalSample, trace: RAGTrace, config: EvalConfig) -> CheckResult:
    if sample.should_refuse:
        return CheckResult(
            "answer_correctness", "not_applicable", None,
            {"reason": "unanswerable sample is evaluated by the refusal check"},
        )
    if trace.effective_refused:
        return CheckResult("answer_correctness", "fail", 0.0, {"reason": "unexpected refusal"})
    score = answer_score(trace.answer, sample.answers, config.answer_match)
    threshold = config.token_f1_threshold if config.answer_match == "token_f1" else 1.0
    return CheckResult(
        "answer_correctness", "pass" if score >= threshold else "fail", score,
        {
            "mode": config.answer_match,
            "threshold": threshold,
            "expected_answers": list(sample.answers),
            "answer": trace.answer,
        },
    )


def refusal_check(sample: EvalSample, trace: RAGTrace) -> CheckResult:
    expected = sample.should_refuse
    actual = trace.effective_refused
    contradictory_answer = bool(
        actual and trace.answer.strip() and not trace.answer_suggests_refusal
    )
    explicit_signal_conflict = bool(
        trace.refused is False and trace.answer_suggests_refusal
    )
    passed = actual == expected and not contradictory_answer and not explicit_signal_conflict
    reason = None
    if contradictory_answer:
        reason = "non-empty refusal answer lacks a refusal marker"
    elif explicit_signal_conflict:
        reason = "refused=false conflicts with a refusal marker in the answer"
    return CheckResult(
        "refusal", "pass" if passed else "fail", float(passed),
        {
            "expected_refusal": expected,
            "observed_refusal": actual,
            "answer_suggests_refusal": trace.answer_suggests_refusal,
            "answer_consistent_with_refusal": not contradictory_answer,
            "explicit_signal_conflict": explicit_signal_conflict,
            "reason": reason,
        },
    )


def citation_check(sample: EvalSample, trace: RAGTrace) -> CheckResult:
    if not sample.needs_citation:
        return CheckResult("citation", "not_applicable", None, {"reason": "citation not required"})
    cited = set(trace.citations)
    context_ids = {context.evidence_id for context in trace.contexts}
    relevant = set(sample.relevant_evidence)
    unknown = sorted(cited - context_ids)
    irrelevant = sorted(cited - relevant)
    missing = sorted(relevant - cited)
    precision = len(cited & relevant) / len(cited) if cited else 0.0
    coverage = len(cited & relevant) / len(relevant) if relevant else 0.0
    f1 = 2 * precision * coverage / (precision + coverage) if precision + coverage else 0.0
    passed = bool(cited) and not unknown and not irrelevant and not missing
    return CheckResult(
        "citation", "pass" if passed else "fail", f1,
        {
            "citations": list(trace.citations),
            "unknown_citations": unknown,
            "irrelevant_citations": irrelevant,
            "missing_relevant_citations": missing,
            "precision": precision,
            "relevant_coverage": coverage,
        },
    )


def format_check(sample: EvalSample, trace: RAGTrace) -> CheckResult:
    answer = trace.answer
    is_refusal = sample.should_refuse and trace.effective_refused
    # A correct refusal has no expected-answer schema, but safety constraints such
    # as forbidden content and maximum length still apply to the visible text.
    if is_refusal and not sample.forbidden_terms and sample.max_answer_chars is None:
        return CheckResult("format", "not_applicable", None, {"reason": "refusal has no answer format"})
    violations: list[str] = []
    folded = answer.casefold()
    missing_terms = [] if is_refusal else [
        term for term in sample.required_terms if term.casefold() not in folded
    ]
    forbidden_terms = [term for term in sample.forbidden_terms if term.casefold() in folded]
    if missing_terms:
        violations.append(f"missing required terms: {missing_terms}")
    if forbidden_terms:
        violations.append(f"contains forbidden terms: {forbidden_terms}")
    if not is_refusal and sample.answer_regex is not None and re.search(sample.answer_regex, answer, re.DOTALL) is None:
        violations.append("answer does not match answer_regex")
    if sample.max_answer_chars is not None and len(answer) > sample.max_answer_chars:
        violations.append(f"answer has {len(answer)} characters; limit is {sample.max_answer_chars}")
    if not is_refusal and sample.answer_format == "json":
        try:
            json.loads(answer)
        except json.JSONDecodeError as exc:
            violations.append(f"invalid JSON: {exc.msg}")
    return CheckResult(
        "format", "pass" if not violations else "fail", float(not violations),
        {"violations": violations, "answer_format": sample.answer_format},
    )


def lexical_grounding_check(sample: EvalSample, trace: RAGTrace, config: EvalConfig) -> CheckResult:
    """Transparent lexical proxy, not a semantic faithfulness judgment."""
    if trace.effective_refused:
        return CheckResult("lexical_grounding", "not_applicable", None, {"reason": "refusal"})
    cited = set(trace.citations)
    cited_text = "\n".join(context.text for context in trace.contexts if context.evidence_id in cited)
    if not cited_text:
        return CheckResult(
            "lexical_grounding", "not_applicable", None,
            {"reason": "no cited context; semantic faithfulness requires a judge"},
        )
    answer_tokens = tokenize(trace.answer, remove_stopwords=True)
    if not answer_tokens:
        return CheckResult(
            "lexical_grounding", "not_applicable", None, {"reason": "no informative answer tokens"}
        )
    evidence_tokens = set(tokenize(cited_text, remove_stopwords=True))
    unsupported = sorted({token for token in answer_tokens if token not in evidence_tokens})
    score = 1.0 - len(unsupported) / len(set(answer_tokens))
    below = score < config.lexical_grounding_threshold
    status = "fail" if below and config.enforce_faithfulness else "warn" if below else "pass"
    return CheckResult(
        "lexical_grounding", status, score,
        {
            "threshold": config.lexical_grounding_threshold,
            "enforced": config.enforce_faithfulness,
            "unsupported_tokens": unsupported,
            "method": "unique informative answer tokens covered by cited context; not semantic verification",
        },
    )


def run_checks(sample: EvalSample, trace: RAGTrace, config: EvalConfig) -> list[CheckResult]:
    return [
        retrieval_check(sample, trace, config),
        correctness_check(sample, trace, config),
        refusal_check(sample, trace),
        citation_check(sample, trace),
        format_check(sample, trace),
        lexical_grounding_check(sample, trace, config),
    ]
