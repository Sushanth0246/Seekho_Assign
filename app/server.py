"""Tiny web server (Python standard library only)."""
import base64
import binascii
import json
import os
import secrets
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import llm, tutor
from .samples import SAMPLES

ROOT = Path(__file__).resolve().parent.parent
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
MAX_BODY = 12 * 1024 * 1024
MAX_SESSIONS = 200
sessions = {}
lock = threading.Lock()


class BadRequest(ValueError):
    pass


def api_read(body):
    images = body.get("images")
    if not isinstance(images, list) or not 1 <= len(images) <= 2:
        raise BadRequest("Add one or two photos.")
    for image in images:
        if not isinstance(image, dict) or image.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            raise BadRequest("Use a JPG, PNG or WEBP photo.")
        try:
            base64.b64decode(image.get("data", ""), validate=True)
        except (binascii.Error, TypeError, ValueError):
            raise BadRequest("That photo could not be read.")
    result = llm.ask_json(llm.READ_PROMPT, images)
    lines = [str(x) for x in result.get("lines") or [] if str(x).strip()]
    if not result.get("readable") or not lines:
        raise BadRequest("I couldn't read that clearly. Try a brighter, straighter photo, or type it.")
    return {"question": str(result.get("question") or ""), "lines": lines}


def api_start(body):
    sample = body.get("sample")
    if sample:
        if sample not in SAMPLES:
            raise BadRequest("Unknown sample.")
        session = tutor.new_session("", [], sample=sample)
    else:
        question = str(body.get("question") or "").strip()[:1000]
        raw = body.get("lines")
        lines = [str(x).strip()[:200] for x in raw if str(x).strip()] if isinstance(raw, list) else []
        if not question or not 1 <= len(lines) <= 30:
            raise BadRequest("I need the question and between 1 and 30 lines of your working.")
        session = tutor.new_session(question, lines, str(body.get("language")))
    sid = secrets.token_urlsafe(16)
    with lock:
        if len(sessions) >= MAX_SESSIONS:
            sessions.pop(next(iter(sessions)))
        sessions[sid] = session
    return {"session": sid, "state": tutor.view(session)}


def api_act(body):
    session = sessions.get(str(body.get("session")))
    if not session:
        raise BadRequest("This session has ended. Please start again.")
    value = body.get("value")
    kind = body.get("type")
    if kind in ("spot", "choice") and not isinstance(value, int):
        raise BadRequest("Pick one of the options.")
    with lock:
        tutor.act(session, kind, str(value)[:500] if isinstance(value, str) else value)
        return {"state": tutor.view(session)}


ROUTES = {"/api/read": api_read, "/api/start": api_start, "/api/act": api_act}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, content, mime):
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def _json(self, data, status=HTTPStatus.OK):
        self._send(status, json.dumps(data).encode(), "application/json")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/config":
            return self._json({
                "hasKey": llm.has_key(), "model": llm.model_name(), "languages": tutor.LANGUAGES,
                "samples": [{"id": k, "label": v["label"]} for k, v in SAMPLES.items()]})
        if path in STATIC:
            name, mime = STATIC[path]
            return self._send(HTTPStatus.OK, (ROOT / "static" / name).read_bytes(), mime)
        self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        route = ROUTES.get(self.path)
        if not route:
            return self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
        # Requiring JSON stops other websites from quietly posting to this server.
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._json({"error": "Send JSON."}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= MAX_BODY:
                raise BadRequest("The upload is too large.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise BadRequest("Bad request.")
            self._json(route(body))
        except llm.ModelError as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_GATEWAY)
        except BadRequest as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except ValueError:
            self._json({"error": "Bad request."}, HTTPStatus.BAD_REQUEST)
        except Exception:
            self.log_error("unexpected error")
            import traceback
            traceback.print_exc()
            self._json({"error": "Something went wrong. Please try again."}, HTTPStatus.INTERNAL_SERVER_ERROR)


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def main():
    load_env()
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    print(f"Break Point is running at http://{host}:{port}")
    print("AI key found." if llm.has_key() else "No GEMINI_API_KEY: photos and typed questions will not work.")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
