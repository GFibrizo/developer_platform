"""Isolated fixture web services and a small, independently persistent HTTP proxy."""

import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

release = int(os.environ.get("RELEASE") or 0)
path = Path("/data/route.json")
initial = {"generation": 0, "sequence": 0, "operation": None, "weight42": 0}


def route():
    return json.loads(path.read_text()) if path.exists() else initial


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if release:
            status = (
                503 if release == 42 and not Path("/data/healthy").exists() else 200
            )
            return self.send_json(
                status,
                {
                    "release": release,
                    "digest": os.environ["IMAGE_DIGEST"],
                    "settings": os.environ["SETTINGS"],
                    "healthy": status == 200,
                },
            )
        state = route()
        if self.path == "/route":
            return self.send_json(200, state)
        target = 42 if secrets.randbelow(100) < state["weight42"] else 41
        try:
            response = urlopen(f"http://app{target}:8080/healthz", timeout=1)
        except HTTPError as exc:
            response = exc
        except OSError:
            return self.send_json(502, {"error": "upstream unavailable"})
        with response:
            self.send_json(response.status, json.load(response))

    def do_PUT(self):
        if release or self.path != "/route":
            return self.send_error(404)
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        before, after = data["expected"], data["desired"]
        current = route()
        if current == after:
            return self.send_json(200, current)
        # A stale or retried writer cannot overwrite a newer route.
        if (
            current != before
            or (after["generation"], after["sequence"])
            <= (current["generation"], current["sequence"])
            or after["weight42"] not in (0, 5, 95, 100)
        ):
            return self.send_json(409, current)
        temporary = path.with_suffix(".tmp")
        with temporary.open("w") as out:
            json.dump(after, out)
            out.flush()
            os.fsync(out.fileno())
        temporary.replace(path)
        return self.send_json(200, after)


class Public(Handler):
    def do_PUT(self):
        self.send_error(405)


if not release:
    from threading import Thread

    public = HTTPServer(("0.0.0.0", 8081), Public)
    Thread(target=public.serve_forever, daemon=True).start()

# Serialize compare-and-set and atomic file replacement in one proxy process.
HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
