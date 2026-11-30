import json
from pathlib import Path

from ragreg.cli import main


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "evals" / "sample_dataset.jsonl"
BASELINE = ROOT / "examples" / "traces" / "baseline.jsonl"
CANDIDATE = ROOT / "examples" / "traces" / "candidate.jsonl"
EXAMPLE_CONFIG = ROOT / "configs" / "example.yaml"
CI_CONFIG = ROOT / "configs" / "ci.yaml"


def test_validate_and_end_to_end_cli(tmp_path):
    assert main(["validate", "--dataset", str(DATASET), "--traces", str(BASELINE)]) == 0
    baseline_dir = tmp_path / "baseline"
    candidate_dir = tmp_path / "candidate"
    assert main([
        "run", "--dataset", str(DATASET), "--traces", str(BASELINE),
        "--config", str(EXAMPLE_CONFIG), "--name", "baseline", "--output-dir", str(baseline_dir),
    ]) == 0
    assert main([
        "run", "--dataset", str(DATASET), "--traces", str(CANDIDATE),
        "--config", str(EXAMPLE_CONFIG), "--name", "candidate", "--output-dir", str(candidate_dir),
    ]) == 0
    baseline_report = json.loads((baseline_dir / "run.json").read_text())
    candidate_report = json.loads((candidate_dir / "run.json").read_text())
    assert baseline_report["summary"]["passed"] == 7
    assert candidate_report["summary"]["passed"] == 8
    assert (candidate_dir / "report.html").is_file()

    comparison_dir = tmp_path / "comparison"
    assert main([
        "compare", "--baseline", str(baseline_dir / "run.json"),
        "--candidate", str(candidate_dir / "run.json"), "--config", str(CI_CONFIG),
        "--output-dir", str(comparison_dir),
    ]) == 1
    comparison = json.loads((comparison_dir / "comparison.json").read_text())
    assert comparison["summary"]["new_failures_count"] == 3
    assert comparison["summary"]["fixed_count"] == 4
    assert comparison["summary"]["persistent_failures_count"] == 1
    assert len(comparison["source"]["baseline_sha256"]) == 64
    assert len(comparison["source"]["candidate_sha256"]) == 64
    assert not comparison["gates"]["passed"]
    assert "CI 门禁" in (comparison_dir / "report.html").read_text()


def test_run_with_absolute_gate_exit_codes(tmp_path):
    passing = tmp_path / "passing.yaml"
    passing.write_text("gates:\n  min_metrics:\n    pass_rate: 0.0\n")
    failing = tmp_path / "failing.yaml"
    failing.write_text("gates:\n  min_metrics:\n    pass_rate: 1.0\n")
    assert main([
        "run", "--dataset", str(DATASET), "--traces", str(CANDIDATE),
        "--config", str(passing), "--output-dir", str(tmp_path / "pass"),
    ]) == 0
    assert main([
        "run", "--dataset", str(DATASET), "--traces", str(CANDIDATE),
        "--config", str(failing), "--output-dir", str(tmp_path / "fail"),
    ]) == 1


def test_cli_input_error_and_comparison_only_gate(tmp_path):
    assert main(["validate", "--dataset", str(tmp_path / "missing.jsonl")]) == 2
    bad_config = tmp_path / "bad.yaml"
    bad_config.write_text("answer_match: []\n")
    assert main([
        "run", "--dataset", str(DATASET), "--traces", str(CANDIDATE),
        "--config", str(bad_config), "--output-dir", str(tmp_path / "bad"),
    ]) == 2
    assert main([
        "run", "--dataset", str(DATASET), "--traces", str(CANDIDATE),
        "--config", str(CI_CONFIG), "--output-dir", str(tmp_path / "out"),
    ]) == 2


def test_manual_template_cli_roundtrip(tmp_path):
    output = tmp_path / "manual.jsonl"
    assert main([
        "manual-template", "--dataset", str(DATASET), "--traces", str(CANDIDATE),
        "--output", str(output),
    ]) == 0
    records = [json.loads(line) for line in output.read_text().splitlines()]
    assert len(records) == 12
    assert records[0]["reviewer"] == "TODO"
