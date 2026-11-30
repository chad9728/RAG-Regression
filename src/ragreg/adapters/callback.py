"""Adapter for an in-process Python callable."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Mapping

from ..schema import EvalSample, RAGTrace


class CallbackAdapter:
    def __init__(self, callback: Callable[[EvalSample], RAGTrace | Mapping[str, Any]]) -> None:
        self.callback = callback

    def run(self, sample: EvalSample) -> RAGTrace | Mapping[str, Any]:
        return self.callback(sample)
