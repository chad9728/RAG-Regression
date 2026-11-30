"""JSONL/YAML input loading and reproducibility helpers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable

import yaml

from .schema import EvalSample, RAGTrace, SchemaError


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_records(path: str | Path) -> list[tuple[Any, str]]:
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchemaError(f"cannot read '{source}': {exc}") from exc
    suffix = source.suffix.lower()
    if suffix == ".jsonl":
        records: list[tuple[Any, str]] = []
        for line_number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            try:
                records.append((json.loads(line), f"{source}:{line_number}"))
            except json.JSONDecodeError as exc:
                raise SchemaError(f"{source}:{line_number}: invalid JSON: {exc.msg}") from exc
        return records
    if suffix in {".yaml", ".yml"}:
        try:
            raw = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise SchemaError(f"{source}: invalid YAML: {exc}") from exc
        if isinstance(raw, dict):
            key = "samples" if "samples" in raw else "traces" if "traces" in raw else None
            if key is None:
                raise SchemaError(f"{source}: YAML root must be a list or contain 'samples'/'traces'")
            raw = raw[key]
        if not isinstance(raw, list):
            raise SchemaError(f"{source}: expected a list of records")
        return [(item, f"{source}:record[{index}]") for index, item in enumerate(raw)]
    if suffix == ".json":
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SchemaError(f"{source}: invalid JSON: {exc}") from exc
        if not isinstance(raw, list):
            raise SchemaError(f"{source}: JSON input must contain a list")
        return [(item, f"{source}:record[{index}]") for index, item in enumerate(raw)]
    raise SchemaError(f"unsupported input extension '{source.suffix}'; use .jsonl, .yaml, .yml, or .json")


def load_dataset(path: str | Path) -> list[EvalSample]:
    samples = [EvalSample.from_dict(raw, owner) for raw, owner in _read_records(path)]
    _ensure_unique(samples, "sample")
    return samples


def load_traces(path: str | Path) -> list[RAGTrace]:
    traces = [RAGTrace.from_dict(raw, owner) for raw, owner in _read_records(path)]
    _ensure_unique(traces, "trace", id_name="sample_id")
    return traces


def _ensure_unique(items: Iterable[Any], kind: str, id_name: str = "id") -> None:
    seen: set[str] = set()
    for item in items:
        item_id = getattr(item, id_name)
        if item_id in seen:
            raise SchemaError(f"duplicate {kind} id '{item_id}'")
        seen.add(item_id)


def dump_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_json(path: str | Path) -> Any:
    source = Path(path)
    try:
        return json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SchemaError(f"cannot load JSON '{source}': {exc}") from exc
