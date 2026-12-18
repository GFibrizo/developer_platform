import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class LocalRuntime:
    def request(self, host, path="/healthz", payload=None):
        req = Request(
            f"http://{host}:8080{path}",
            data=json.dumps(payload).encode() if payload else None,
            method="PUT" if payload else "GET",
        )
        try:
            response = urlopen(req, timeout=1)
        except HTTPError as exc:
            response = exc
        with response:
            data = json.load(response)
            if response.status not in (200, 503):
                raise OSError(f"Runtime returned HTTP {response.status}")
            return dict(data, status=response.status)

    def route(self):
        result = self.request("proxy", "/route")
        result.pop("status")
        return result

    def observe(self):
        return {
            "route": self.route(),
            "production": self.request("proxy", "/"),
            "staging": self.request("staging"),
            "probes": {str(n): self.request(f"app{n}") for n in (41, 42)},
        }

    def shift(self, before, after):
        self.request("proxy", "/route", {"expected": before, "desired": after})
