from __future__ import annotations

from ragreg.schema import EvalSample, EvidenceContext, RAGTrace


def make_sample(**overrides) -> EvalSample:
    raw = {
        "id": "q1",
        "question": "What is the answer?",
        "question_type": "fact_lookup",
        "relevant_evidence": ["e1"],
        "expected_answer": "42",
        "document_id": "doc-a",
        "difficulty": "easy",
        "tags": ["smoke"],
    }
    raw.update(overrides)
    return EvalSample.from_dict(raw)


def make_trace(**overrides) -> RAGTrace:
    raw = {
        "sample_id": "q1",
        "answer": "The answer is 42.",
        "contexts": [{"evidence_id": "e1", "text": "The answer is 42."}],
        "citations": ["e1"],
        "refused": False,
    }
    raw.update(overrides)
    return RAGTrace.from_dict(raw)


__all__ = ["make_sample", "make_trace", "EvalSample", "EvidenceContext", "RAGTrace"]
