# Contributing to RAG-Regression

Thanks for improving RAG regression testing. Contributions should strengthen at
least one of the project's core paths: per-version comparison, failure-stage
localization, deterministic checks, or CI gates.

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
pytest
make coverage
bash examples/run_example.sh
```

The demo's strict comparison gate intentionally exits 1; the wrapper script treats
that exact result as success. Before submitting a change, run the full test suite
and ensure new behavior has a focused unit or integration test.

## Design rules

1. Keep deterministic checks separate from human and LLM judgments.
2. Do not silently turn missing data into zero-cost, zero-latency, or passing cases.
3. Preserve sample-level details and the support count behind aggregate metrics.
4. New failure stages require a reproducible trace fixture and a diagnosis test.
5. Keep the HTML report standalone and escape untrusted questions/answers.
6. Avoid mandatory framework dependencies. Adapters belong in `ragreg.adapters`
   and should use small protocols or optional integrations.
7. Never commit credentials, private documents, proprietary traces, or data without
   a clear redistribution license. Synthetic fixtures are preferred.

## Proposing an adapter or check

Open an issue with a minimal input/output contract, an anonymized example, the
metric or failure stage it enables, and how reproducibility metadata is recorded.
An external judge must expose its model, prompt version, and implementation version;
it must not overwrite deterministic verdicts.

## Pull requests

Keep changes scoped, update documentation and `CHANGELOG.md` for user-visible
changes, and describe the commands used to verify the PR. By contributing, you agree
that your code is licensed under MIT and original sample data under CC0.
