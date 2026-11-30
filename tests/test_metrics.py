import math

import pytest

from ragreg.metrics import ndcg_at_k, percentile, recall_at_k, reciprocal_rank_at_k


def test_recall_at_k_counts_all_relevant_evidence():
    ranked = ["a", "x", "b"]
    relevant = {"a", "b"}
    assert recall_at_k(ranked, relevant, 1) == 0.5
    assert recall_at_k(ranked, relevant, 2) == 0.5
    assert recall_at_k(ranked, relevant, 3) == 1.0


def test_reciprocal_rank_respects_cutoff():
    assert reciprocal_rank_at_k(["x", "a"], {"a"}, 1) == 0.0
    assert reciprocal_rank_at_k(["x", "a"], {"a"}, 2) == 0.5
    assert reciprocal_rank_at_k(["a"], {"a"}, 1) == 1.0


def test_binary_ndcg_matches_manual_value():
    ranked = ["x", "a", "b"]
    relevant = {"a", "b"}
    dcg = 1 / math.log2(3) + 1 / math.log2(4)
    idcg = 1 + 1 / math.log2(3)
    assert ndcg_at_k(ranked, relevant, 3) == pytest.approx(dcg / idcg)
    assert ndcg_at_k(ranked, relevant, 1) == 0.0


def test_empty_relevance_is_zero_and_report_support_excludes_it():
    assert recall_at_k(["a"], [], 3) == 0.0
    assert reciprocal_rank_at_k(["a"], [], 3) == 0.0
    assert ndcg_at_k(["a"], [], 3) == 0.0


@pytest.mark.parametrize("function", [recall_at_k, reciprocal_rank_at_k, ndcg_at_k])
def test_metrics_reject_non_positive_k(function):
    with pytest.raises(ValueError):
        function(["a"], {"a"}, 0)


def test_linear_percentiles():
    assert percentile([], 0.95) == 0.0
    assert percentile([10], 0.95) == 10
    assert percentile([10, 20, 30, 40], 0.5) == 25
    assert percentile([10, 20, 30, 40], 0.95) == pytest.approx(38.5)
    with pytest.raises(ValueError):
        percentile([1], 1.1)
