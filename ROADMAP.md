# Roadmap

The roadmap is evidence-driven: prefer reproducible user problems over adding a
large collection of loosely related metrics.

## v0.1 — current scope

- Standard dataset/trace contract and deterministic local runner.
- Retrieval/generation/citation/refusal/format checks and stage diagnosis.
- Baseline comparison, HTML reports, and CI gates.
- Python/HTTP integration and manual/LLM review extension points.

## Next candidates

- Additional opt-in framework adapters contributed with small public fixtures.
- Per-slice differential gates (for example, maximum pass-rate drop for `table`).
- Pairwise judge stability reports and manual/LLM agreement summaries.
- Optional span-level citation offsets and evidence highlighting.
- GitHub Action annotation output and PR summaries.
- A documented TraceKB adapter once an upstream public trace contract is available.

## Later / only after user validation

- Distributed execution for very large suites.
- Semantic claim/evidence entailment checkers with calibrated human agreement.
- Authentication and deployment hardening for a shared evaluation service.

## Good first issues

- Add a regression fixture for a currently misclassified failure.
- Improve multilingual refusal patterns with false-positive tests.
- Add an adapter for a framework you actively use, without new core dependencies.
- Improve HTML accessibility and keyboard navigation.

## Explicit non-goals

Building a RAG application, hosting proprietary evaluation data, or treating a single
LLM judge score as ground truth are not project goals.
