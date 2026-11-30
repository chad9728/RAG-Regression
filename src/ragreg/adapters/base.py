"""Framework-neutral RAG adapter contract."""

from __future__ import annotations

from typing import Any, Mapping, Protocol, runtime_checkable

from ..schema import EvalSample, RAGTrace, SchemaError


class AdapterError(RuntimeError):
    pass


@runtime_checkable
class RAGAdapter(Protocol):
    def run(self, sample: EvalSample) -> RAGTrace | Mapping[str, Any]: ...


def coerce_trace(result: RAGTrace | Mapping[str, Any], sample: EvalSample) -> RAGTrace:
    if isinstance(result, RAGTrace):
        trace = result
    elif isinstance(result, Mapping):
        raw = dict(result)
        raw.setdefault("sample_id", sample.id)
        trace = RAGTrace.from_dict(raw, owner=f"adapter result for '{sample.id}'")
    else:
        raise AdapterError(f"adapter for '{sample.id}' returned {type(result).__name__}, expected a trace or object")
    if trace.sample_id != sample.id:
        raise AdapterError(f"adapter returned sample_id '{trace.sample_id}' for '{sample.id}'")
    return trace


def collect_traces(adapter: RAGAdapter, samples: list[EvalSample]) -> list[RAGTrace]:
    traces: list[RAGTrace] = []
    for sample in samples:
        try:
            result = adapter.run(sample)
            traces.append(coerce_trace(result, sample))
        except (SchemaError, AdapterError):
            raise
        except Exception as exc:
            raise AdapterError(f"adapter failed for sample '{sample.id}': {exc}") from exc
    return traces
