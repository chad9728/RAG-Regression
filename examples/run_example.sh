#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [[ -x "$ROOT/.venv/bin/ragreg" ]]; then
  RAGREG="$ROOT/.venv/bin/ragreg"
else
  RAGREG="${RAGREG:-ragreg}"
fi

"$RAGREG" validate --dataset evals/sample_dataset.jsonl --traces examples/traces/baseline.jsonl
"$RAGREG" run --dataset evals/sample_dataset.jsonl --traces examples/traces/baseline.jsonl \
  --config configs/example.yaml --name baseline --output-dir examples/reports/baseline
"$RAGREG" run --dataset evals/sample_dataset.jsonl --traces examples/traces/candidate.jsonl \
  --config configs/example.yaml --name candidate --output-dir examples/reports/candidate

# The bundled candidate deliberately introduces three failures. The strict CI gate
# must exit 1; any other exit code is an unexpected script failure.
set +e
"$RAGREG" compare --baseline examples/reports/baseline/run.json \
  --candidate examples/reports/candidate/run.json --config configs/ci.yaml \
  --output-dir examples/reports/comparison
status=$?
set -e
if [[ $status -ne 1 ]]; then
  echo "Expected the demonstration CI gate to exit 1, got $status" >&2
  exit 1
fi
echo "Demo complete. The intentional CI regression was detected (exit 1)."
echo "Open examples/reports/comparison/report.html"
