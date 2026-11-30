"""Command-line interface for evaluation, comparison, collection, and serving."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from . import __version__
from .adapters import AdapterError, HTTPRAGAdapter, collect_traces
from .compare import compare_runs
from .config import EvalConfig, GateConfig, load_config
from .evaluator import Evaluator
from .gates import check_gates
from .io import dump_json, file_sha256, load_dataset, load_json, load_traces
from .report import render_comparison_report, render_run_report, write_html
from .review import load_manual_reviews, manual_review_template
from .schema import SchemaError
from .server import serve


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ragreg",
        description="RAG regression testing, failure localization, HTML reports, and CI gates.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="Validate dataset and optional trace files")
    validate.add_argument("--dataset", required=True)
    validate.add_argument("--traces")

    run = commands.add_parser("run", help="Evaluate traces and write JSON + HTML reports")
    run.add_argument("--dataset", required=True)
    run.add_argument("--traces", required=True)
    run.add_argument("--output-dir", required=True)
    run.add_argument("--config")
    run.add_argument("--name")
    run.add_argument("--manual-reviews")

    compare = commands.add_parser("compare", help="Compare two aligned run.json files")
    compare.add_argument("--baseline", required=True)
    compare.add_argument("--candidate", required=True)
    compare.add_argument("--output-dir", required=True)
    compare.add_argument("--config", help="Defaults to gates stored in the candidate run")

    template = commands.add_parser("manual-template", help="Create a fillable human-review JSONL template")
    template.add_argument("--dataset", required=True)
    template.add_argument("--traces", required=True)
    template.add_argument("--output", required=True)

    collect = commands.add_parser("collect", help="Collect traces from an existing HTTP RAG endpoint")
    collect.add_argument("--dataset", required=True)
    collect.add_argument("--endpoint", required=True)
    collect.add_argument("--output", required=True)
    collect.add_argument("--timeout", type=float, default=60.0)
    collect.add_argument("--header", action="append", default=[], help="HTTP header as Name=Value; repeatable")

    server = commands.add_parser("serve", help="Serve the fixed dataset as a local evaluation API")
    server.add_argument("--dataset", required=True)
    server.add_argument("--config")
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=8765)
    return parser


def _has_gates(gates: GateConfig) -> bool:
    return bool(gates.min_metrics or gates.max_metric_drops or gates.max_new_failures is not None)


def _reject_comparison_gates(config: EvalConfig) -> None:
    if config.gates.max_metric_drops or config.gates.max_new_failures is not None:
        raise SchemaError("max_metric_drops and max_new_failures require the 'compare' command")


def _run(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    _reject_comparison_gates(config)
    samples = load_dataset(args.dataset)
    traces = load_traces(args.traces)
    reviews = load_manual_reviews(args.manual_reviews) if args.manual_reviews else None
    source = {
        "dataset_path": str(args.dataset),
        "dataset_sha256": file_sha256(args.dataset),
        "traces_path": str(args.traces),
        "traces_sha256": file_sha256(args.traces),
        "config_path": str(args.config) if args.config else None,
        "config_sha256": file_sha256(args.config) if args.config else None,
    }
    report = Evaluator(config).evaluate(
        samples, traces, run_name=args.name or Path(args.traces).stem,
        source=source, manual_reviews=reviews,
    )
    if _has_gates(config.gates):
        report["gates"] = check_gates(report, config.gates)
    output = Path(args.output_dir)
    dump_json(output / "run.json", report)
    write_html(output / "report.html", render_run_report(report))
    metrics = report["summary"]["metrics"]
    print(
        f'{report["run_name"]}: {report["summary"]["passed"]}/{report["summary"]["total"]} passed; '
        f'Recall@{config.k}={metrics["recall_at_k"]:.3f}; '
        f'MRR={metrics["mrr"]:.3f}; answer={metrics["answer_accuracy"]:.3f}'
    )
    print(f"JSON: {output / 'run.json'}\nHTML: {output / 'report.html'}")
    if "gates" in report:
        print(f'CI gates: {"PASS" if report["gates"]["passed"] else "FAIL"}')
        return 0 if report["gates"]["passed"] else 1
    return 0


def _compare(args: argparse.Namespace) -> int:
    baseline = load_json(args.baseline)
    candidate = load_json(args.candidate)
    comparison = compare_runs(baseline, candidate)
    comparison["source"] = {
        "baseline_path": str(args.baseline),
        "baseline_sha256": file_sha256(args.baseline),
        "candidate_path": str(args.candidate),
        "candidate_sha256": file_sha256(args.candidate),
        "config_path": str(args.config) if args.config else None,
        "config_sha256": file_sha256(args.config) if args.config else None,
    }
    config = load_config(args.config) if args.config else EvalConfig.from_dict(candidate.get("config", {}))
    if _has_gates(config.gates):
        comparison["gates"] = check_gates(
            candidate, config.gates, baseline=baseline,
            new_failure_count=comparison["summary"]["new_failures_count"],
        )
    output = Path(args.output_dir)
    dump_json(output / "comparison.json", comparison)
    write_html(output / "report.html", render_comparison_report(comparison))
    summary = comparison["summary"]
    print(
        f'{comparison["baseline_run"]} -> {comparison["candidate_run"]}: '
        f'new failures={summary["new_failures_count"]}, fixed={summary["fixed_count"]}, '
        f'persistent={summary["persistent_failures_count"]}'
    )
    print(f"JSON: {output / 'comparison.json'}\nHTML: {output / 'report.html'}")
    if "gates" in comparison:
        print(f'CI gates: {"PASS" if comparison["gates"]["passed"] else "FAIL"}')
        return 0 if comparison["gates"]["passed"] else 1
    return 0


def _write_traces(path: str, traces: list) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(json.dumps(trace.to_dict(), ensure_ascii=False) + "\n" for trace in traces),
        encoding="utf-8",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return _run(args)
        if args.command == "compare":
            return _compare(args)
        if args.command == "validate":
            samples = load_dataset(args.dataset)
            message = f"OK: {len(samples)} samples"
            if args.traces:
                traces = load_traces(args.traces)
                sample_ids = {sample.id for sample in samples}
                trace_ids = {trace.sample_id for trace in traces}
                if sample_ids != trace_ids:
                    raise SchemaError(
                        f"dataset/trace ids differ; missing traces={sorted(sample_ids - trace_ids)}, "
                        f"unknown traces={sorted(trace_ids - sample_ids)}"
                    )
                message += f", {len(traces)} traces"
            print(message)
            return 0
        if args.command == "manual-template":
            content = manual_review_template(load_dataset(args.dataset), load_traces(args.traces))
            target = Path(args.output)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            print(f"Manual review template: {target}")
            return 0
        if args.command == "collect":
            headers: dict[str, str] = {}
            for item in args.header:
                if "=" not in item:
                    raise SchemaError("--header must use Name=Value")
                name, value = item.split("=", 1)
                if not name.strip():
                    raise SchemaError("--header name cannot be empty")
                headers[name.strip()] = value
            adapter = HTTPRAGAdapter(args.endpoint, timeout=args.timeout, headers=headers)
            traces = collect_traces(adapter, load_dataset(args.dataset))
            _write_traces(args.output, traces)
            print(f"Collected {len(traces)} traces: {args.output}")
            return 0
        if args.command == "serve":
            config = load_config(args.config)
            _reject_comparison_gates(config)
            samples = load_dataset(args.dataset)
            print(f"RAG-Regression listening on http://{args.host}:{args.port} (development only)")
            serve(args.host, args.port, samples, config)
            return 0
        parser.error("unknown command")
    except (SchemaError, AdapterError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
