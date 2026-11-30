"""Deterministic ranking metrics with binary relevance."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> float:
    relevant = set(relevant_ids)
    if not relevant:
        return 0.0
    if k <= 0:
        raise ValueError("k must be positive")
    hits = relevant.intersection(ranked_ids[:k])
    return len(hits) / len(relevant)


def reciprocal_rank_at_k(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> float:
    relevant = set(relevant_ids)
    if not relevant:
        return 0.0
    if k <= 0:
        raise ValueError("k must be positive")
    for rank, evidence_id in enumerate(ranked_ids[:k], start=1):
        if evidence_id in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> float:
    relevant = set(relevant_ids)
    if not relevant:
        return 0.0
    if k <= 0:
        raise ValueError("k must be positive")
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, evidence_id in enumerate(ranked_ids[:k], start=1)
        if evidence_id in relevant
    )
    ideal_hits = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_hits + 1))
    return dcg / idcg if idcg else 0.0


def percentile(values: Sequence[float], quantile: float) -> float:
    """Linear-interpolated percentile; quantile is in [0, 1]."""
    if not values:
        return 0.0
    if not 0 <= quantile <= 1:
        raise ValueError("quantile must be between 0 and 1")
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight
