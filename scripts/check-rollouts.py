"""Run only in the disposable local acceptance project."""

import json
import os
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

if not os.environ.get("COMPOSE_PROJECT_NAME", "").startswith(
    ("platform-drill-", "platform-m1-check")
):
    raise SystemExit("Use make test-live")
API = "http://127.0.0.1:" + os.environ["API_PORT"] + "/v1/"
APP = "inventory-api"
BASE = "environments/" + APP + ".production/"
URL = "http://127.0.0.1:" + os.environ["APP_PORT"] + "/" + APP + "/production"


def call(path, data=None, expect=200, key=None):
    req = Request(
        path if path.startswith("http") else API + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "content-type": "application/json",
            "x-workspace": "local",
            "idempotency-key": key or str(uuid4()),
        },
    )
    try:
        response = urlopen(req, timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        assert response.status == expect, (
            path,
            data,
            expect,
            response.status,
            raw[:550],
        )
        return json.loads(raw)


def docker(*args):
    return subprocess.check_output(
        ["docker", "compose", "exec", "-T", "runner", "python3", *args], text=True
    )


def exercise(mode, n=0):
    return json.loads(docker("drill.py", APP, mode, str(n)))


def wait(fn, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = call("apps/" + APP)
        if fn(state):
            return state
        time.sleep(0.3)
    raise AssertionError(
        (
            state["builds"][0],
            state["staging"]["operation"],
            state["production"]["operation"],
        )
    )


def start(strategy, action, marker=None):
    data = {"strategy": strategy, "action": action}
    if marker:
        data["config_id"] = call(BASE + "configs", {"marker": marker}, 201)["id"]
    plan = call(BASE + "plans", data)
    before = call("apps/" + APP)["production"]
    assert not before["operation"] or before["operation"]["finished"]
    key = str(uuid4())
    path = "plans/" + plan["id"] + "/confirm"
    op = call(path, {}, 202, key)
    assert call(path, {}, 202, key) == op
    return op["id"], plan["review"]["candidate"]


def phase(name):
    state = wait(lambda s: s["production"]["operation"]["phase"] == name)
    return state["production"]


def verified(snap):
    phase("verified")
    result = call(URL)
    for k in ("digest", "settings", "revision"):
        assert snap[k] == result[k], (result, snap)
    assert result["release"] == snap["number"]
    print("Verified", snap["number"], snap["settings"], snap["digest"][:19], flush=True)


def run():
    body = {
        "branch": "main",
        "team": "Fulfillment",
        "repository": "fulfillment/" + APP,
        "port": 8080,
        "health_path": "/healthz",
        "replicas": 4,
    }
    for field, value in [("port", 0), ("branch", "dev"), ("health_path", "bad")]:
        call("apps", {**body, field: value}, 422)
    call("apps", {**body, "team": "Platform"}, 409)
    call("apps", body, 201)
    call("apps", body, 409)
    data = wait(lambda s: s["staging"]["stable"])
    assert data["builds"][0]["digest"] == call(data["staging"]["url"])["digest"]
    call(URL, expect=404)
    call(BASE + "plans", {"strategy": "blue-green"}, 409)
    draft = call(BASE + "plans", {"strategy": "initial"})
    assert draft["review"]["baseline"] is None and draft["review"]["recovery"] is None
    exercise("probe", 1)
    start("initial", "promote")
    phase("rejected")
    call(URL, expect=404)
    exercise("clear")
    _, first = start("initial", "retry")
    verified(first)
    assert len(call("apps/" + APP)["builds"]) == 1
    print("Initial private rejection and retry passed", flush=True)

    docker("builds.py", APP, "--broken")
    wait(lambda s: s["builds"][0]["status"] == "failed")
    verified(first)
    sha = docker("builds.py", APP).strip()
    stage = wait(lambda s: s["staging"]["stable"]["revision"] == sha)
    assert (
        len(stage["builds"]) == 3
        and stage["staging"]["stable"]["digest"] == stage["builds"][0]["digest"]
    )
    _, second = start("blue-green", "promote")
    verified(second)
    assert len(call("apps/" + APP)["builds"]) == 3
    for mode in ("artifact", "secret"):
        exercise(mode, 1)
        call(BASE + "plans", {"strategy": "blue-green", "action": "rollback"}, 409)
        exercise("clear")
    exercise("evict", 1)
    _, restored = start("blue-green", "rollback")
    verified(restored)
    assert first == restored
    print("Build failure, merge, cold restore and dependency checks passed", flush=True)

    for method in ("blue-green", "canary", "rolling", "canary-safe"):
        op, candidate = start(method, "config", "marker-" + method)
        assert candidate["digest"] == first["digest"]
        if method == "canary":
            phase("paused")
            call("operations/" + op + "/approve", {}, 202)
            call("operations/" + op + "/approve", {}, 409)
        if method == "canary-safe":
            phase("analyzing")
            time.sleep(4.2)
            assert call("operations/" + op)["phase"] == "analyzing"
            exercise("load")
        verified(candidate)
        if method == "rolling":
            events = call("operations/" + op)["events"]
            assert all(not event["payload"]["weights"] for event in events)
            assert {
                event["payload"]["counts"].get(str(candidate["number"]), 0)
                for event in events
                if event["payload"]["counts"] is not None
            } == {0, 1, 2, 3, 4}
        _, revert = start("blue-green", "rollback")
        verified(revert)
        assert revert == first
        print("Settings and rollback passed", method, flush=True)
    exercise("batch", 2)
    start("rolling", "config", "failed-batch")
    phase("recovered")
    exercise("clear")
    assert call(URL)["settings"] == first["settings"]
    _, candidate = start("canary-safe", "config", "bad-metrics")
    phase("analyzing")
    exercise("errors", candidate["number"])
    exercise("load")
    phase("recovered")
    exercise("clear")
    assert call(URL)["settings"] == first["settings"]
    print("Failed batch and per-pool error recovery passed", flush=True)


if __name__ == "__main__":
    run()
