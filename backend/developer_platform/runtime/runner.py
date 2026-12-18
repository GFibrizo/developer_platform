"""Small internal RPC adapter for the isolated local build and process supervisor."""

import json
from urllib.error import HTTPError
from urllib.request import urlopen


class Unavailable(ValueError):
    pass


def call(action, **data):
    try:
        with urlopen(
            "http://runner:7070/" + action,
            json.dumps(data).encode(),
            timeout=75 if action == "build" else 4,
        ) as resp:
            return json.load(resp)
    except HTTPError as exc:
        if exc.code == 409:
            raise Unavailable(json.load(exc)["error"]) from exc
        raise OSError("Runner or registry unavailable") from exc
