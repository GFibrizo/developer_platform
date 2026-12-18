"""Inject a test condition inside the isolated runner, never through the portal."""

import json
import sys
from urllib.request import urlopen

app, mode, n = sys.argv[1:]
body = {"target": app + ".production", "mode": mode, "number": int(n)}
with urlopen(
    "http://127.0.0.1:7070/exercise", json.dumps(body).encode(), timeout=15
) as r:
    print(json.dumps(json.load(r), indent=2))
