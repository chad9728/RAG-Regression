"""Development-only HTTP evaluation server implemented with the standard library."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from typing import Any

from . import __version__
from .config import EvalConfig
from .evaluator import Evaluator
from .gates import check_gates
from .schema import EvalSample, RAGTrace, SchemaError


MAX_REQUEST_BYTES = 10 * 1024 * 1024


def make_server(
    host: str,
    port: int,
    samples: list[EvalSample],
    config: EvalConfig | None = None,
) -> ThreadingHTTPServer:
    evaluation_config = config or EvalConfig()
    evaluator = Evaluator(evaluation_config)

    class EvaluationHandler(BaseHTTPRequestHandler):
        server_version = "RAGRegression/0.1"

        def _send(self, status: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 (stdlib handler API)
            if self.path == "/health":
                self._send(200, {"status": "ok", "version": __version__, "samples": len(samples)})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802 (stdlib handler API)
            if self.path != "/v1/evaluate":
                self._send(404, {"error": "not found"})
                return
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self._send(415, {"error": "Content-Type must be application/json"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"error": "invalid Content-Length"})
                return
            if length <= 0 or length > MAX_REQUEST_BYTES:
                self._send(413 if length > MAX_REQUEST_BYTES else 400, {"error": "invalid or excessive request size"})
                return
            try:
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict) or set(payload) - {"run_name", "traces"}:
                    raise SchemaError("body must be an object containing only run_name and traces")
                raw_traces = payload.get("traces")
                if not isinstance(raw_traces, list):
                    raise SchemaError("'traces' must be a list")
                traces = [
                    RAGTrace.from_dict(raw, f"trace[{index}]") for index, raw in enumerate(raw_traces)
                ]
                run_name = payload.get("run_name", "http-run")
                if not isinstance(run_name, str) or not run_name.strip():
                    raise SchemaError("'run_name' must be a non-empty string")
                report = evaluator.evaluate(samples, traces, run_name=run_name)
                if evaluation_config.gates.min_metrics:
                    report["gates"] = check_gates(report, evaluation_config.gates)
                self._send(200, report)
            except (json.JSONDecodeError, UnicodeDecodeError, SchemaError, ValueError) as exc:
                self._send(400, {"error": str(exc)})

        def log_message(self, format: str, *args: Any) -> None:
            # Keep standard stderr access logs; this method exists to make the
            # handler easy to subclass/silence in integrations and tests.
            super().log_message(format, *args)

    return ThreadingHTTPServer((host, port), EvaluationHandler)


def serve(host: str, port: int, samples: list[EvalSample], config: EvalConfig | None = None) -> None:
    server = make_server(host, port, samples, config)
    try:
        server.serve_forever()
    finally:
        server.server_close()
