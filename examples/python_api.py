"""Run the bundled candidate through the in-process Python adapter API."""

from pathlib import Path

from ragreg import Evaluator, load_config, load_dataset, load_traces
from ragreg.adapters import CallbackAdapter, collect_traces


ROOT = Path(__file__).resolve().parents[1]
samples = load_dataset(ROOT / "evals" / "sample_dataset.jsonl")
recorded = {trace.sample_id: trace for trace in load_traces(ROOT / "examples" / "traces" / "candidate.jsonl")}


def run_rag(sample):
    """Replace this lookup with your application's call and trace conversion."""
    return recorded[sample.id].to_dict()


traces = collect_traces(CallbackAdapter(run_rag), samples)
report = Evaluator(load_config(ROOT / "configs" / "example.yaml")).evaluate(
    samples, traces, run_name="python-api-demo"
)
print(f"Passed: {report['summary']['passed']}/{report['summary']['total']}")
for case in report["cases"]:
    if not case["passed"]:
        print(f"{case['sample_id']}: {case['failure_stage']} ({', '.join(case['failure_checks'])})")
