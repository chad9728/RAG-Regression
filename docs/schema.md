# Dataset and trace schema

The canonical exchange formats are UTF-8 JSONL (one object per non-empty line) and
YAML (a list, or a mapping with `samples:` / `traces:`). Unknown fields, duplicate
IDs, invalid regexes, and wrong types fail validation with a record/line location.

## Evaluation sample

| Field | Type / default | Meaning |
|---|---|---|
| `id` | non-empty string, required | Stable alignment key across experiments |
| `question` | string, required | User question |
| `question_type` | string, `fact_lookup` | Slice key; common values include `multi_hop`, `table`, `unanswerable`, `adversarial` |
| `relevant_evidence` | list[str], `[]` | Expected evidence IDs; empty for unanswerable cases |
| `expected_answer` | string | Required for answerable cases |
| `acceptable_answers` | list[str], `[]` | Alternative references, checked with the same match mode |
| `should_refuse` | bool, `false` | Whether the correct behavior is refusal |
| `document_id` | string, `unknown` | Document slice |
| `difficulty` | string, `medium` | Difficulty slice |
| `tags` | list[str], `[]` | Arbitrary additional slices |
| `required_terms` / `forbidden_terms` | list[str], `[]` | Case-insensitive lexical constraints |
| `answer_regex` | string/null | Python regex searched with DOTALL |
| `answer_format` | `text` / `json` | `json` requires a parseable JSON answer |
| `max_answer_chars` | positive int/null | Python Unicode character count |
| `citation_required` | bool/null | Defaults to true for answerable cases with relevant evidence |
| `metadata` | object, `{}` | User-owned provenance; JSON-compatible values and string object keys are required |

For multi-evidence cases, retrieval recall counts all declared IDs and citation check
expects every declared relevant ID to be cited. Keep this list to evidence required
for a complete answer, rather than every tangentially related chunk. Setting
`citation_required=true` on an answerable sample requires at least one relevant
evidence ID; otherwise citation accuracy would have no valid reference set.

## RAG trace

| Field | Type / default | Meaning |
|---|---|---|
| `sample_id` | string, required | Must match a dataset ID |
| `answer` | string, `""` | Final generated answer |
| `contexts` | list[object], `[]` | Ordered evidence sent to generation; each object requires `evidence_id` and non-empty `text`, optional finite `score` and `metadata` |
| `citations` | list[str], `[]` | Evidence IDs cited by the answer |
| `refused` | bool/null, `null` | Explicit system outcome; null enables conservative phrase detection |
| `retrieval_ids` | list[str]/null | Ordered retriever output **before** reranking |
| `reranked_ids` | list[str]/null | Ordered final ranking **after** reranking |
| `latency_ms` | non-negative number/null | End-to-end observation; null means not recorded |
| `cost_usd` | non-negative number/null | Observed cost; null means not recorded |
| `metadata` | object, `{}` | Record retriever, embedding, reranker, model, prompt, and versions here |

Final retrieval metrics use `reranked_ids` when present, otherwise `contexts` order.
Reranking diagnosis requires both `retrieval_ids` and `reranked_ids`. If the relevant
item satisfies the recall threshold before reranking but not after, the primary stage
is `reranking`; without both logs, it remains `retrieval`.

`contexts` supplies cited text for the lexical-grounding proxy. A reranked ID without
context text can affect ranking metrics but cannot support citation grounding.

A missing trace becomes an `execution` failure in the report. A trace whose ID is not
in the dataset is an input error. Duplicate sample or trace IDs are rejected.

## Manual review JSONL

Generate a template with `ragreg manual-template`. Required review fields are
`sample_id` and `reviewer`; `correctness`, `faithfulness`, and `citation_accuracy`
accept `pass`, `fail`, `uncertain`, or `not_applicable`. `notes` is free text.
Template display fields (`question`, `answer`, `retrieved_ids`, etc.) may remain in
the file. Import reviews with `ragreg run --manual-reviews ...`.
