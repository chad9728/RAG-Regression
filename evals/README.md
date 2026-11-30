# Sample evaluation data

`sample_dataset.jsonl` is an original, fully synthetic test suite about a fictional
“Aurora” product. No third-party documentation, private data, or model output is
included. The text and traces were hand-authored for this repository.

- Code: MIT license (repository root).
- Sample questions, evidence snippets, and traces: CC0 1.0; see `DATA_LICENSE`.
- The baseline/candidate traces intentionally contain errors. They are test fixtures,
  not claims about any real RAG system or product.

The suite covers fact lookup, multi-hop evidence, a table question, an unanswerable
question, adversarial context, JSON formatting, citation errors, and reranking.
`expected_answer` values are deliberately short so deterministic `contains` checks
are reproducible. For a real project, add acceptable alternatives and human review
instead of treating exact wording as the only correct answer.
