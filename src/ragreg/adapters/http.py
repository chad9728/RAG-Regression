"""Minimal HTTP client adapter for an existing RAG endpoint (stdlib only)."""

from __future__ import annotations

import json
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ..schema import EvalSample, RAGTrace
from .base import AdapterError


MAX_RESPONSE_BYTES = 10 * 1024 * 1024


class _NoRedirectHandler(HTTPRedirectHandler):
    """Disable redirects so credentials are never forwarded to another origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HTTPRAGAdapter:
    """POST each sample as JSON and expect one RAG trace object in response.

    Request: {"id", "question", "question_type", "tags", "metadata"}.
    Response: a trace object; sample_id may be omitted and is filled from the request.
    """

    def __init__(
        self,
        endpoint: str,
        timeout: float = 60.0,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        if not endpoint.startswith(("http://", "https://")):
            raise ValueError("endpoint must use http:// or https://")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.endpoint = endpoint
        self.timeout = timeout
        self.headers = dict(headers or {})
        self._opener = build_opener(_NoRedirectHandler)

    def run(self, sample: EvalSample) -> RAGTrace | Mapping[str, Any]:
        payload = json.dumps({
            "id": sample.id,
            "question": sample.question,
            "question_type": sample.question_type,
            "tags": list(sample.tags),
            "metadata": sample.metadata,
        }, ensure_ascii=False).encode("utf-8")
        request = Request(
            self.endpoint,
            data=payload,
            method="POST",
            headers={"Content-Type": "application/json", "Accept": "application/json", **self.headers},
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                declared_length = response.headers.get("Content-Length")
                if declared_length is not None:
                    try:
                        too_large = int(declared_length) > MAX_RESPONSE_BYTES
                    except ValueError as exc:
                        raise AdapterError("RAG endpoint returned invalid Content-Length") from exc
                    if too_large:
                        raise AdapterError(f"RAG response exceeds {MAX_RESPONSE_BYTES} bytes")
                body = response.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise AdapterError(f"RAG response exceeds {MAX_RESPONSE_BYTES} bytes")
        except HTTPError as exc:
            detail = exc.read(1024).decode("utf-8", errors="replace")
            raise AdapterError(f"RAG endpoint returned HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise AdapterError(f"RAG endpoint request failed: {exc.reason}") from exc
        try:
            result = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AdapterError("RAG endpoint returned invalid JSON") from exc
        if not isinstance(result, dict):
            raise AdapterError("RAG endpoint response must be a JSON object")
        return result
