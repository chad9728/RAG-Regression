.PHONY: install test coverage demo validate

install:
	python3 -m pip install -e '.[dev]'

test:
	python3 -m pytest

coverage:
	python3 -m coverage run -m pytest
	python3 -m coverage report

validate:
	PYTHONPATH=src python3 -m ragreg validate --dataset evals/sample_dataset.jsonl --traces examples/traces/candidate.jsonl

demo:
	bash examples/run_example.sh
