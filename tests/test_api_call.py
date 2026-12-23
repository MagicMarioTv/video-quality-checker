"""The real API call, sent to a fake server on this machine. Nothing leaves it and nothing is spent."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from tests.test_checker import FAULT, answer
from vqc import explain, run


class FakeServer(BaseHTTPRequestHandler):
    replies, requests = [], []

    def do_POST(self):
        self.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        status, body = self.replies.pop(0)
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def message(text, stop="end_turn"):
    return 200, {"id": "msg_1", "type": "message", "role": "assistant", "model": explain.MODEL, "stop_reason": stop, "stop_sequence": None,
                 "content": [{"type": "text", "text": text}] if text else [], "usage": {"input_tokens": 900, "output_tokens": 100}}


def failure(status, kind):
    return status, {"type": "error", "error": {"type": kind, "message": "fake"}}


class ApiCall(unittest.TestCase):
    def go(self, *replies):
        FakeServer.replies, FakeServer.requests = list(replies), []
        server = HTTPServer(("127.0.0.1", 0), FakeServer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        spending = run.new_spending(1.0)
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "fake", "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}"}):
            try:
                result = run.with_retries(lambda: explain.explain([FAULT], explain.ask_claude, spending), explain.TryAgain, sleep=lambda s: None)
            except Exception as error:
                result = error
        return result, len(FakeServer.requests), spending

    def test_busy_then_fine(self):
        (words, tries), calls, spending = self.go(failure(529, "overloaded_error"), failure(429, "rate_limit_error"), message(answer()))
        self.assertEqual((tries, calls), (3, 3))  # the SDK's own hidden retries are off
        self.assertAlmostEqual(spending["dollars"], 900 * 0.10 / 1e6 + 100 * 0.50 / 1e6)
        self.assertEqual(FakeServer.requests[0]["output_config"]["format"]["type"], "json_schema")

    def test_a_bad_key_and_a_refusal_are_not_tried_again(self):
        for reply in (failure(401, "authentication_error"), message("", "refusal")):
            result, calls, _ = self.go(reply)
            self.assertIsInstance(result, explain.GiveUp)
            self.assertEqual(calls, 1)

    def test_an_answer_cut_short_is_tried_again(self):
        (words, tries), _, _ = self.go(message(answer()[:40], "max_tokens"), message(answer()))
        self.assertEqual(tries, 2)


if __name__ == "__main__":
    unittest.main()
