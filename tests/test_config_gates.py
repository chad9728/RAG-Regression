import pytest

from ragreg.config import EvalConfig, GateConfig, load_config
from ragreg.gates import check_gates
from ragreg.schema import SchemaError


def summary(**metrics):
    values = {name: 0.5 for name in [
        "pass_rate", "recall_at_k", "mrr", "ndcg_at_k", "answer_accuracy",
        "citation_accuracy", "refusal_accuracy", "format_pass_rate", "lexical_grounding",
    ]}
    values.update(metrics)
    return {"summary": {"metrics": values}}


def test_config_validation_and_yaml_loading(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("k: 3\nanswer_match: token_f1\ngates:\n  min_metrics:\n    recall_at_k: 0.8\n")
    config = load_config(path)
    assert config.k == 3
    assert config.gates.min_metrics == {"recall_at_k": 0.8}
    with pytest.raises(SchemaError, match="unknown metric"):
        EvalConfig.from_dict({"gates": {"min_metrics": {"accuracy": 1}}})
    with pytest.raises(SchemaError, match="between 0 and 1"):
        EvalConfig.from_dict({"token_f1_threshold": 2})
    with pytest.raises(SchemaError, match="answer_match"):
        EvalConfig.from_dict({"answer_match": []})
    with pytest.raises(SchemaError, match="non-negative"):
        EvalConfig.from_dict({"gates": {"min_metrics": {"mrr": float("nan")}}})


def test_absolute_gates():
    result = check_gates(summary(pass_rate=0.7), GateConfig(min_metrics={"pass_rate": 0.8, "mrr": 0.5}))
    assert not result["passed"]
    assert [check["passed"] for check in result["checks"]] == [False, True]


def test_relative_gates_and_new_failures():
    baseline = summary(pass_rate=0.9, recall_at_k=0.8)
    candidate = summary(pass_rate=0.85, recall_at_k=0.7)
    result = check_gates(
        candidate,
        GateConfig(max_metric_drops={"pass_rate": 0.1, "recall_at_k": 0.05}, max_new_failures=0),
        baseline=baseline,
        new_failure_count=2,
    )
    assert [check["passed"] for check in result["checks"]] == [True, False, False]


def test_relative_gates_require_baseline():
    with pytest.raises(ValueError, match="requires a baseline"):
        check_gates(summary(), GateConfig(max_metric_drops={"mrr": 0.1}))
    with pytest.raises(ValueError, match="requires a baseline"):
        check_gates(summary(), GateConfig(max_new_failures=0))
