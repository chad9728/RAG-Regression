<div align="center">
  <img src="docs/assets/rag-regression-banner.png" alt="RAG-Regression: capture traces, compare versions, and decide releases" width="100%">
  <br>
  <h3>Ship RAG improvements without losing the cases that used to work.</h3>
  <p><strong>Version diffs → failure localization → CI gates</strong></p>
  <p>
    <a href="https://github.com/chad9728/RAG-Regression/actions/workflows/ci.yml"><img src="https://github.com/chad9728/RAG-Regression/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
    <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-10b981" alt="MIT license"></a>
    <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/Version-0.1.0-8b5cf6" alt="Version 0.1.0"></a>
  </p>
  <p>
    <a href="#quick-start">Quick start</a> ·
    <a href="examples/reports/comparison/report.html">HTML comparison</a> ·
    <a href="docs/evaluation.md">Evaluation guide</a>
  </p>
  <p><strong>English</strong> · <a href="README.zh-CN.md"><strong>简体中文</strong></a></p>
</div>

> **中文用户：完整中文版已经提供。** RAG-Regression 用于发现 RAG 版本退化、定位失败阶段并阻断 CI 发布。请阅读[中文版 README](README.zh-CN.md)。

RAG-Regression aligns per-sample traces from two RAG versions on the same dataset to answer three questions: **which cases regressed, where the failures originated, and whether CI should block the change**. It produces auditable JSON/HTML reports and meaningful process exit codes.

## A release gate, not another leaderboard

| 🔎 Compare releases | 🧭 Locate failures | 🚦 Gate CI |
|---|---|---|
| Align baseline and candidate traces by `sample_id` | Separate retrieval, reranking, generation, citation, refusal, and format failures | Turn absolute thresholds and new regressions into exit codes |
| **📊 Slice results** | **🧾 Audit evidence** | **🔌 Integrate anywhere** |
| Break down question type, document, difficulty, and tags | Keep inputs, checks, transitions, provenance, and standalone HTML reports | Use the CLI, Python API, callback adapter, or generic HTTP adapter |

It is a version-diff, failure-localization, and CI-gate tool—**not a metrics catalogue or a RAG chat/orchestration framework**. Deterministic rules control pass/fail decisions. Human reviews and user-supplied LLM judges are attached for audit; they never override those rules.

## Why version diffs matter

A retriever, reranker, prompt, or generation-model change can raise an aggregate score while breaking cases that used to pass. RAG-Regression aligns baseline and candidate results by `sample_id` and separates:

- **New failures**: baseline pass → candidate fail;
- **Fixed**: baseline fail → candidate pass;
- **Persistent failures / stable passes**: the pass state is unchanged;
- **Improved / worsened**: based on per-case `quality_score`, independently of the pass-state groups.

Each failed case receives a primary stage: `execution`, `refusal`, `retrieval`, `reranking`, `generation`, `citation`, or `format`. `failure_checks` still records every failed rule, not just the primary stage.

Comparison also checks per-case `sample` content and requires matching `k`, answer-match mode, thresholds, and `enforce_faithfulness`. `schema_version` and `package_version` must match too; if they differ, re-evaluate both trace sets with one Evaluator version. Incompatible run reports are rejected; `gates` do not participate in this compatibility check.

## Checked-in example results

These figures come from the checked-in [baseline run](examples/reports/baseline/run.json), [candidate run](examples/reports/candidate/run.json), and [comparison](examples/reports/comparison/comparison.json). **All 12 Aurora samples, evidence snippets, and both trace sets are hand-authored synthetic fixtures. `mock-extractive-v1/v2` are trace labels only; no real model was called. These are not performance results for a real RAG system or model.**

| Result | Count | Samples and primary failure stages |
|---|---:|---|
| Baseline passed | **7/12** | 5 cases failed |
| Candidate passed | **8/12** | 4 cases failed |
| New failures | **3** | S007 `retrieval`; S008 `citation`; S009 `format` |
| Fixed | **4** | S002 `retrieval`; S005 `refusal`; S006 `generation`; S011 `reranking` |
| Persistent failures | **1** | S010 `generation` |

The candidate passes 8 rather than 7 cases, but introduces 3 new failures. The bundled strict gate fails because candidate `pass_rate=0.666667 < 0.75` and `new_failures=3 > 0`; `compare` therefore exits **1**. An aggregate improvement must not hide case-level regressions.

Open the self-contained HTML reports directly:

- [Baseline HTML](examples/reports/baseline/report.html)
- [Candidate HTML](examples/reports/candidate/report.html)
- [Comparison HTML](examples/reports/comparison/report.html) · [Comparison JSON](examples/reports/comparison/comparison.json)

## From traces to a release decision

```mermaid
flowchart TD
    A["Baseline traces"] --> C["Align by sample_id"]
    B["Candidate traces"] --> C
    C --> D["Deterministic checks"]
    D --> E["Failure-stage localization"]
    D --> F["Metric and slice deltas"]
    E --> G["Auditable JSON + HTML"]
    F --> G
    G --> H{"Configured release gates"}
    H -->|"All pass"| I["CI exit 0"]
    H -->|"Regression detected"| J["CI exit 1"]
```

The comparison does not rerun traces. A malformed input, incompatible evaluator version, or adapter failure exits **2** instead of being misreported as a quality regression.

## Installation

Requires **Python >= 3.10**. From the repository root:

```bash
python -m pip install -e '.[dev]'
```

The `dev` extra installs pytest and coverage. Evaluation itself has only PyYAML as a runtime dependency. Use the installed `ragreg` command, or equivalently `python -m ragreg`.

## Quick start

These commands use the checked-in [sample dataset](evals/sample_dataset.jsonl), [baseline traces](examples/traces/baseline.jsonl), [candidate traces](examples/traces/candidate.jsonl), and [example configuration](configs/example.yaml):

```bash
ragreg validate \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/baseline.jsonl

ragreg run \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/baseline.jsonl \
  --config configs/example.yaml \
  --name baseline \
  --output-dir examples/reports/baseline

ragreg run \
  --dataset evals/sample_dataset.jsonl \
  --traces examples/traces/candidate.jsonl \
  --config configs/example.yaml \
  --name candidate \
  --output-dir examples/reports/candidate

# This comparison intentionally fails the gate; expected exit code: 1.
ragreg compare \
  --baseline examples/reports/baseline/run.json \
  --candidate examples/reports/candidate/run.json \
  --config configs/ci.yaml \
  --output-dir examples/reports/comparison
```

Alternatively, run `bash examples/run_example.sh`. The script expects that intentional exit code `1` and finishes normally only when the regression is detected. Each `run` writes `run.json` and `report.html`; each `compare` writes `comparison.json` and `report.html`.

### Minimal CI gate configuration

```yaml
k: 2
gates:
  min_metrics:
    pass_rate: 0.75
  max_metric_drops:
    recall_at_k: 0.0
  max_new_failures: 0
```

`min_metrics` sets absolute candidate thresholds. `max_metric_drops` limits `baseline - candidate`; `max_new_failures` limits baseline-pass/candidate-fail cases. The latter two require `compare`. Every configured check must pass for the gate to pass.

**Without configured gates, `run` and `compare` return 0 after writing reports even if individual cases fail.** Configure gates and consume the CLI exit code to block CI.

## Minimal input format

JSONL, YAML, and JSON are supported. These examples use **JSONL: one object per line**. Dataset and trace records align through `id == sample_id`.

`dataset.jsonl`:

```jsonl
{"id":"q1","question":"What is the timeout?","relevant_evidence":["doc#timeout"],"expected_answer":"30 seconds"}
```

`traces.jsonl`:

```jsonl
{"sample_id":"q1","answer":"The timeout is 30 seconds.","contexts":[{"evidence_id":"doc#timeout","text":"The timeout is 30 seconds."}],"citations":["doc#timeout"]}
```

- `relevant_evidence` contains relevant evidence IDs. Answerable samples require a non-empty `expected_answer`. An answerable sample with `citation_required=true` must also declare at least one relevant evidence ID.
- `contexts` records evidence IDs and text for citation and lexical-grounding checks. When `reranked_ids` is absent, context order is also the final ranking.
- `retrieval_ids` is the ordered pre-reranking list; `reranked_ids` is the ordered post-reranking list. Reranking localization requires both, with pre-reranking recall meeting the threshold and final recall failing it.
- `citations` refers to evidence IDs in `contexts`. `refused` can explicitly record refusal. With `refused=true`, a non-empty `answer` must still contain a recognizable refusal phrase; with `refused=false`, the answer must not contain one. Either conflict fails the `refusal` check.
- Omitted or `null` `latency_ms` / `cost_usd` means not recorded and is excluded from that field's support; an explicit numeric `0` is counted as zero. `metadata` is optional, must contain JSON-compatible values, and every nested object key must be a string.

For defaults, strict validation, and full configuration, see [Architecture and data contracts](docs/architecture.md) and [Evaluation and CI gates](docs/evaluation.md) (both in Chinese).

## CLI and exit codes

| Command | Purpose |
|---|---|
| `ragreg validate` | Validate a dataset and optional traces; when both are supplied, their ID sets must match |
| `ragreg run` | Run deterministic checks and write single-run JSON/HTML reports |
| `ragreg compare` | Align two `run.json` files and write version diffs, gates, and JSON/HTML reports |
| `ragreg manual-template` | Create a fillable human-review JSONL template |
| `ragreg collect` | Collect traces from an existing HTTP RAG endpoint |
| `ragreg serve` | Serve a fixed dataset through the development HTTP evaluation API |

| Exit code | Meaning |
|---:|---|
| **0** | The command succeeded; if gates were configured, all passed. Without gates, this does not imply all cases passed |
| **1** | Reports were written, but at least one configured CI gate failed |
| **2** | Argument, input, schema, configuration, file, or adapter error; the report flow did not complete normally |

## Python API and HTTP adaptation

The public package exports `Evaluator`, `EvalConfig`, `GateConfig`, `EvalSample`, `EvidenceContext`, `RAGTrace`, `load_config`, `load_dataset`, and `load_traces`:

```python
from ragreg import Evaluator, load_config, load_dataset, load_traces

samples = load_dataset("evals/sample_dataset.jsonl")
traces = load_traces("examples/traces/baseline.jsonl")
report = Evaluator(load_config("configs/example.yaml")).evaluate(
    samples, traces, run_name="baseline"
)
print(report["summary"]["passed"])  # 7
```

Use `CallbackAdapter` for an in-process callable, or `HTTPRAGAdapter` plus `collect_traces` for an existing HTTP service:

```python
from ragreg.adapters import HTTPRAGAdapter, collect_traces

adapter = HTTPRAGAdapter("http://127.0.0.1:8000/rag", timeout=60)
traces = collect_traces(adapter, samples)
```

This thin HTTP client sends `id`, `question`, `question_type`, `tags`, and `metadata` to **your endpoint**, and expects one trace JSON object in response. The response may omit `sample_id`; the adapter fills it from the request sample. The equivalent collector is `ragreg collect --dataset ... --endpoint ... --output ...`; repeat `--header 'Name=Value'` for request headers. To prevent Authorization/Cookie forwarding to another origin, automatic redirects are disabled and 3xx responses become adapter errors. Responses are capped at 10 MiB using both declared Content-Length and actual bytes read, including chunked responses.

`ragreg serve` is the reverse direction: it exposes a fixed dataset through `GET /health` and `POST /v1/evaluate` for local development. **The built-in HTTP server is development-only, without production authentication, TLS, or deployment guarantees; it is not a RAG chat service.**

## Review, reproducibility, and limits

- Generate reviews with `manual-template`, attach them using `run --manual-reviews`, or pass a custom implementation of the `Judge` protocol to `Evaluator`. Each judge must provide non-empty, JSON-compatible `model`, `prompt_version`, and `judge_version` metadata. Review data is retained in reports but **does not change `passed`, deterministic `quality_score`, or CI gates**.
- CLI run reports record package version, UTC timestamp, configuration, input paths and SHA-256 hashes, and judge metadata. CLI comparisons additionally record baseline/candidate report and optional config paths and SHA-256 hashes. Record model, prompt, retriever, and index versions yourself in trace `metadata` or `source`; the tool does not discover them automatically.
- `lexical_grounding` measures answer-token coverage by cited context. **It is not built-in semantic faithfulness evaluation.** Below-threshold results warn by default; `enforce_faithfulness: true` makes them deterministic failures, but still does not prove semantic faithfulness.

## Documentation

- [Architecture and data contracts](docs/architecture.md) (Chinese): Mermaid flow, complete fields, ranking semantics, failure-stage precedence, adapters, HTTP API, and reproducibility records.
- [Schema reference](docs/schema.md): compact dataset, trace, and human-review JSONL field reference.
- [Integration guide](docs/integration.md): Python callbacks, existing HTTP endpoints, and the development evaluation server.
- [Evaluation and CI gates](docs/evaluation.md) (Chinese): metric formulas and support, answer/citation/refusal/format checks, version diffs, gates, and review boundaries.
- [Limitations](docs/limitations.md) (Chinese): proxy-metric false positives/negatives, comparison prerequisites, development-only HTTP, and interpretation of the sample data.
- [Sample data notes](evals/README.md) and [sample data license](evals/DATA_LICENSE): scope and CC0 1.0 terms for the hand-authored data.

Read the full [limitations](docs/limitations.md) before using reports as release evidence.
