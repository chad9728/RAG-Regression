from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from ragreg.adapters import AdapterError, CallbackAdapter, HTTPRAGAdapter, collect_traces
from ragreg.config import EvalConfig, GateConfig
from ragreg.server import make_server
import ragreg.adapters.http as http_adapter_module

from conftest import make_sample, make_trace


def test_callback_adapter_and_trace_coercion():
    adapter = CallbackAdapter(lambda sample: {
        "answer": "42", "contexts": [{"evidence_id": "e1", "text": "42"}], "citations": ["e1"]
    })
    traces = collect_traces(adapter, [make_sample()])
    assert traces[0].sample_id == "q1"
    assert traces[0].answer == "42"


def test_adapter_rejects_mismatched_sample_id():
    adapter = CallbackAdapter(lambda sample: {"sample_id": "other", "answer": "42"})
    with pytest.raises(AdapterError, match="returned sample_id"):
        collect_traces(adapter, [make_sample()])


def _start(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


def _stop(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def test_http_rag_adapter_with_real_local_server():
    requests = []

    class RAGHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            payload = json.loads(self.rfile.read(length))
            requests.append(payload)
            body = json.dumps({
                "answer": "42", "contexts": [{"evidence_id": "e1", "text": "42"}],
                "citations": ["e1"], "refused": False,
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), RAGHandler)
    thread = _start(server)
    try:
        endpoint = f"http://127.0.0.1:{server.server_port}/rag"
        adapter = HTTPRAGAdapter(endpoint, timeout=2, headers={"X-Test": "yes"})
        traces = collect_traces(adapter, [make_sample()])
        assert traces[0].sample_id == "q1"
        assert requests[0]["question"] == "What is the answer?"
    finally:
        _stop(server, thread)


def test_http_adapter_rejects_bad_endpoint_and_non_object():
    with pytest.raises(ValueError, match="http"):
        HTTPRAGAdapter("ftp://example.com")

    class BadHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = b"[]"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), BadHandler)
    thread = _start(server)
    try:
        adapter = HTTPRAGAdapter(f"http://127.0.0.1:{server.server_port}", timeout=2)
        with pytest.raises(AdapterError, match="must be a JSON object"):
            adapter.run(make_sample())
    finally:
        _stop(server, thread)


def test_http_adapter_rejects_declared_and_streamed_oversized_responses(monkeypatch):
    monkeypatch.setattr(http_adapter_module, "MAX_RESPONSE_BYTES", 16)

    class LargeHandler(BaseHTTPRequestHandler):
        declare_length = True

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            body = b"x" * 64
            self.send_response(200)
            if self.declare_length:
                self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), LargeHandler)
    thread = _start(server)
    try:
        adapter = HTTPRAGAdapter(f"http://127.0.0.1:{server.server_port}", timeout=2)
        with pytest.raises(AdapterError, match="exceeds 16 bytes"):
            adapter.run(make_sample())
        LargeHandler.declare_length = False
        with pytest.raises(AdapterError, match="exceeds 16 bytes"):
            adapter.run(make_sample())
    finally:
        _stop(server, thread)


def test_http_adapter_never_follows_redirects_or_forwards_credentials():
    redirected_requests = []

    class TargetHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            redirected_requests.append(dict(self.headers))
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    target = ThreadingHTTPServer(("127.0.0.1", 0), TargetHandler)
    target_thread = _start(target)

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/stolen")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    redirector = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
    redirect_thread = _start(redirector)
    try:
        adapter = HTTPRAGAdapter(
            f"http://127.0.0.1:{redirector.server_port}/start",
            timeout=2, headers={"Authorization": "Bearer secret", "Cookie": "private"},
        )
        with pytest.raises(AdapterError, match="HTTP 302"):
            adapter.run(make_sample())
        assert redirected_requests == []
    finally:
        _stop(redirector, redirect_thread)
        _stop(target, target_thread)


def test_evaluation_server_health_success_and_validation_errors():
    sample = make_sample()
    config = EvalConfig(gates=GateConfig(min_metrics={"pass_rate": 1.0}))
    server = make_server("127.0.0.1", 0, [sample], config)
    thread = _start(server)
    root = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(root + "/health", timeout=2) as response:
            health = json.load(response)
        assert health == {"status": "ok", "version": "0.1.0", "samples": 1}

        payload = json.dumps({"run_name": "http-test", "traces": [make_trace().to_dict()]}).encode()
        request = Request(root + "/v1/evaluate", data=payload, headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=2) as response:
            report = json.load(response)
        assert report["summary"]["passed"] == 1
        assert report["gates"]["passed"]

        bad = Request(root + "/v1/evaluate", data=b"{}", headers={"Content-Type": "text/plain"})
        with pytest.raises(HTTPError) as error:
            urlopen(bad, timeout=2)
        assert error.value.code == 415

        unknown = json.dumps({"traces": [{"sample_id": "ghost"}]}).encode()
        bad = Request(root + "/v1/evaluate", data=unknown, headers={"Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            urlopen(bad, timeout=2)
        assert error.value.code == 400
        assert "unknown sample" in json.loads(error.value.read())["error"]
    finally:
        _stop(server, thread)
