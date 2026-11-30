# Changelog

All notable changes are documented here. The project follows Semantic Versioning.

## [0.1.0] - Unreleased

### Added

- Strict JSONL/YAML evaluation sample and RAG trace schemas.
- Recall@K, MRR@K, and binary nDCG@K with explicit metric support counts.
- Deterministic answer, refusal, citation, format, and lexical-grounding checks.
- Retrieval, reranking, generation, citation, refusal, format, and execution diagnosis.
- Question type, document, difficulty, and tag slices.
- Aligned baseline/candidate comparison with new, fixed, persistent, improved, and
  worsened cases.
- Absolute and baseline-relative CI gates with documented exit codes.
- Standalone HTML run/comparison reports and reproducibility hashes.
- Python callback and generic HTTP RAG adapters plus a development evaluation server.
- Manual review templates and an auditable pluggable judge protocol.
- Synthetic CC0 Aurora dataset, two intentionally different runs, and generated reports.
- Unit/integration tests and GitHub Actions for Python 3.10–3.12.
