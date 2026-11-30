# Integrating a RAG system

## Python callback

Implement a callable receiving `EvalSample` and returning `RAGTrace` or a mapping.
The adapter injects `sample_id` when omitted, then validates the result.

```python
from ragreg import Evaluator, load_config, load_dataset
from ragreg.adapters import CallbackAdapter, collect_traces

samples = load_dataset("evals/sample_dataset.jsonl")

def run_rag(sample):
    response = my_rag_app.ask(sample.question)  # Replace with your application.
    return {
        "answer": response.answer,
        "contexts": [
            {"evidence_id": c.stable_id, "text": c.text, "score": c.score}
            for c in response.final_contexts
        ],
        "citations": response.citation_ids,
        "retrieval_ids": response.pre_rerank_ids,
        "reranked_ids": response.post_rerank_ids,
        "refused": response.refused,
        "latency_ms": response.latency_ms,
        "cost_usd": response.cost_usd,
        "metadata": {"model": "model-version", "prompt_version": "v3"},
    }

traces = collect_traces(CallbackAdapter(run_rag), samples)
report = Evaluator(load_config("configs/example.yaml")).evaluate(samples, traces)
```

For TraceKB or another knowledge system, map its stable document/section anchors to
`evidence_id`. The evaluation dataset must use those same IDs. This repository does
not claim a tested TraceKB runtime integration; the mapping above is the extension
contract.

## Existing HTTP RAG endpoint

```bash
ragreg collect --dataset evals/sample_dataset.jsonl \
  --endpoint http://127.0.0.1:8000/ask --output .ragreg/traces.jsonl
ragreg run --dataset evals/sample_dataset.jsonl --traces .ragreg/traces.jsonl \
  --output-dir .ragreg/report
```

Each POST request contains `id`, `question`, `question_type`, `tags`, and `metadata`.
The endpoint must return one trace object (see [schema](schema.md)); `sample_id` may
be omitted. Add a header with `--header 'Authorization=Bearer ...'`, but do not save
secrets in config files or shell history. Prefer a local test instance. Redirects are
rejected rather than followed, so authorization/cookie headers are never forwarded
to a redirect target. Responses are capped at 10 MiB using both declared and actual
body length. The socket timeout is not a total deadline for a continuously dripping
response; use a trusted test endpoint.

## Development evaluation server

```bash
ragreg serve --dataset evals/sample_dataset.jsonl --config configs/example.yaml
```

- `GET /health` returns version and dataset size.
- `POST /v1/evaluate` accepts `{"run_name": "...", "traces": [...]}` and returns a
  complete run report. Missing traces are reported as execution failures; unknown
  trace IDs receive HTTP 400.
- Request body limit is 10 MiB and `Content-Type: application/json` is required.

The server has no authentication, TLS, authorization, persistence, or production
hardening. Keep the default `127.0.0.1` binding and use it only for local development.
