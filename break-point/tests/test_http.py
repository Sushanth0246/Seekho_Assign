"""The real server and model client, with only the network call to Google faked."""
import base64
import io
import json
import os
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from app import llm, server


class Quiet(server.Handler):
    def log_message(self, *args):
        pass


def gemini_reply(data):
    payload = {"candidates": [{"content": {"parts": [{"text": json.dumps(data)}]}}]}
    return io.BytesIO(json.dumps(payload).encode())


class UploadFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Quiet)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def post(self, path, body):
        request = urllib.request.Request(self.base + path, json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        try:
            with self.opener.open(request) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def test_photo_to_diagnosis(self):
        replies = [
            gemini_reply({"readable": True, "question": "Solve 2x + 3 = 11", "lines": ["2x = 14", "x = 7"]}),
            gemini_reply({"kind": "values", "givens": ["2x+3=11"], "solutions": [{"x": "4"}],
                          "lines": ["2x = 14", "x = 7"], "answer_vars": ["x"]}),
            gemini_reply({"nudge": "What happens to +3 when it crosses over?", "mistake": "transposing sign"}),
        ]
        photo = {"mime": "image/jpeg", "data": base64.b64encode(b"fake").decode()}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}), \
                mock.patch.object(llm.urllib.request, "urlopen", side_effect=replies):
            status, read = self.post("/api/read", {"images": [photo]})
            self.assertEqual(status, 200)
            status, started = self.post("/api/start", dict(read, language="English"))
        self.assertEqual(status, 200)
        self.assertTrue(started["state"]["verified"])
        self.assertEqual(started["state"]["phase"], "test")
        self.assertNotIn("solutions", json.dumps(started))

    def test_slow_model_falls_back(self):
        replies = [TimeoutError("The read operation timed out"), gemini_reply({"ok": 1})]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test", "GEMINI_MODEL": ""}), \
                mock.patch.object(llm.urllib.request, "urlopen", side_effect=replies) as call:
            self.assertEqual(llm.ask_json("hi"), {"ok": 1})
        self.assertIn(llm.FALLBACK_MODEL, call.call_args[0][0].full_url)

    def test_bad_input_is_rejected(self):
        self.assertEqual(self.post("/api/read", {"images": []})[0], 400)
        self.assertEqual(self.post("/api/start", {"sample": "nobody"})[0], 400)
        self.assertEqual(self.post("/api/act", {"session": "x"})[0], 400)

    def test_private_files_are_not_served(self):
        for path in ("/.env", "/../run.py", "/app/llm.py"):
            with self.assertRaises(urllib.error.HTTPError):
                self.opener.open(self.base + path)


if __name__ == "__main__":
    unittest.main()
