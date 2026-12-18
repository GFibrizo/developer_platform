"""Local subprocess driver. Only the read-only data plane listens on the public port."""

import json
import math
import os
import random
import socket
import subprocess
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from urllib.request import urlopen

import builds

lock = threading.RLock()
routes_file = builds.ROOT / "routes.json"
routes = json.loads(routes_file.read_text()) if routes_file.exists() else {}
processes = {}
faults = defaultdict(set)
samples = defaultdict(lambda: defaultdict(lambda: deque(maxlen=2000)))
counter = defaultdict(int)


def stop(key):
    process, _ = processes.pop(key)
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=2)


def request(key, snap):
    pid, port = processes[key]
    if pid.poll() is not None:
        raise OSError("Replica unavailable")
    with urlopen(f"http://127.0.0.1:{port}" + snap["health_path"], timeout=1) as r:
        body = json.load(r)
    if any(
        body[k] != snap[f]
        for k, f in (
            ("release", "number"),
            ("revision", "revision"),
            ("settings", "settings"),
            ("digest", "digest"),
        )
    ):
        raise ValueError("Replica identity mismatch")
    return body


def available(target, snap):
    app = target.split(".")[0]
    flags = faults[target]
    if ("secret", snap["number"]) in flags:
        raise ValueError("Secret version unavailable")
    if ("artifact", snap["number"]) in flags:
        raise ValueError("Artifact unavailable")
    builds.manifest(app, snap["digest"])


def ensure(target, snap, count):
    app = target.split(".")[0]
    for slot in range(count):
        key = (target, snap["number"], slot)
        created = key not in processes or processes[key][0].poll() is not None
        if created:
            binary = builds.executable(app, snap["digest"])
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {
                "PORT": str(port),
                "REPLICA": str(slot),
                "RELEASE": str(snap["number"]),
                "SETTINGS": snap["settings"],
                "REVISION": snap["revision"],
                "DIGEST": snap["digest"],
            }
            processes[key] = (subprocess.Popen([str(binary)], env=env), port)
            for _ in range(50):
                try:
                    request(key, snap)
                    break
                except OSError:
                    time.sleep(0.02)
        request(key, snap)
        if ("probe", snap["number"]) in faults[target] or (
            created and ("batch", slot + 1) in faults[target]
        ):
            raise ValueError("Replica failed readiness")


def trim(target, limits):
    for key in list(processes):
        name, number, slot = key
        if name == target and slot >= limits.get(number, 0):
            stop(key)


def handle_traffic(target, record=True):
    state = routes.get(target)
    if not state or not state["pools"]:
        raise KeyError(target)
    pools = state["pools"]
    counter[target] += 1
    active = pools[-1]
    if len(pools) > 1:
        if state["rolling"]:
            active = random.choices(pools, weights=[p["count"] for p in pools])[0]
        elif counter[target] % 100 >= active["weight"]:
            active = pools[0]
    snap = active["snapshot"]
    n = snap["number"]
    start = time.monotonic()
    status = 200
    try:
        result = request((target, n, random.randrange(active["count"])), snap)
        if ("errors", n) in faults[target]:
            status = 503
    except (KeyError, OSError, ValueError):
        status = 503
        result = {"error": "Replica unavailable"}
    if record:
        samples[target][n].append(
            (time.time(), status, (time.monotonic() - start) * 1000)
        )
    return status, result


def report(target):
    state = routes.get(
        target,
        {
            "generation": 0,
            "sequence": 0,
            "operation": None,
            "pools": [],
            "since": 0,
            "rolling": False,
        },
    )
    metrics = {}
    healthy = {}
    for p in state["pools"]:
        snap = p["snapshot"]
        n = snap["number"]
        ready = 0
        for i in range(p["count"]):
            try:
                request((target, n, i), snap)
                if ("probe", n) not in faults[target]:
                    ready += 1
            except (ValueError, OSError, KeyError):
                pass
        healthy[str(n)] = ready
        values = [
            v
            for v in samples[target][n]
            if v[0] >= max(state["since"], time.time() - 60)
        ]
        metrics[str(n)] = {
            "requests": len(values),
            "errors": sum(v[1] >= 500 for v in values),
            "p95": sorted(v[2] for v in values)[math.ceil(0.95 * len(values)) - 1]
            if values
            else None,
        }
    live = None
    if state["pools"]:
        status, data = handle_traffic(target, False)
        live = {**data, "status": status}
    return {
        "generation": state["generation"],
        "operation": state["operation"],
        "sequence": state["sequence"],
        "since": state["since"],
        "healthy": healthy,
        "metrics": metrics,
        "production": live,
        "weights": {}
        if state["rolling"]
        else {str(p["snapshot"]["number"]): p["weight"] for p in state["pools"]},
        "counts": {str(p["snapshot"]["number"]): p["count"] for p in state["pools"]},
    }


def apply(target, p):
    old = report(target)
    desired = p["state"]
    if all(old[k] == desired[k] for k in ("generation", "operation", "sequence")):
        return old
    if any(
        old[k] != p["expected"][k] for k in ("generation", "operation", "sequence")
    ) or (old["generation"], old["sequence"]) >= (
        desired["generation"],
        desired["sequence"],
    ):
        raise ValueError("Conflicting route")
    limits = {}
    for pool in desired["pools"]:
        snap = pool["snapshot"]
        available(target, snap)
        ensure(target, snap, pool["count"])
        limits[snap["number"]] = pool["count"]
    state = {**desired, "since": time.time()}
    tmp = routes_file.with_suffix(".tmp")
    tmp.write_text(json.dumps({**routes, target: state}))
    os.replace(tmp, routes_file)
    routes[target] = state
    if state["rolling"] or p.get("discard"):
        trim(target, limits)
    samples.pop(target, None)
    counter[target] = 0
    return report(target)


def control(action, p):
    if action == "heads":
        return {app: builds.inspect(app) for app in builds.REPOS}
    if action == "build":
        return {"digest": builds.build(p["app"], p["sha"])}
    target = p["target"]
    name, env = target.split(".")
    if name not in builds.REPOS or env not in ("staging", "production"):
        raise ValueError("Unknown target")
    with lock:
        if action == "inspect":
            return report(target)
        if action == "check":
            for snap in p["snapshots"]:
                available(target, snap)
            return report(target)
        if action == "prepare":
            actual = report(target)
            if any(
                actual[k] != p["expected"][k]
                for k in ("generation", "operation", "sequence")
            ):
                raise ValueError("Conflicting route")
            available(target, p["snapshot"])
            previous = p.get("previous")
            if previous:
                available(target, previous)
                trim(
                    target,
                    {
                        previous["number"]: p["replicas"],
                        p["snapshot"]["number"]: p["count"],
                    },
                )
            ensure(target, p["snapshot"], p["count"])
            return report(target)
        if action == "apply":
            return apply(target, p)
        if action == "exercise":
            mode = p["mode"]
            n = p["number"]
            if mode == "clear":
                faults[target].clear()
            elif mode == "evict":
                if str(n) in report(target)["counts"]:
                    raise ValueError("Release is serving")
                for key in list(processes):
                    if key[:2] == (target, n):
                        stop(key)
            elif mode == "load":
                for _ in range(240):
                    handle_traffic(target)
            elif mode in ("probe", "batch", "errors", "artifact", "secret"):
                faults[target].add((mode, n))
            else:
                raise ValueError("Unknown drill")
            return report(target)
        raise ValueError("Unknown action")


class Public(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        target = self.path.split("?")[0].strip("/").replace("/", ".")
        try:
            with lock:
                result = handle_traffic(target)
            self.answer(*result)
        except KeyError:
            self.answer(404, {"error": "No verified route"})


class Control(Public):
    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            result = control(self.path.strip("/"), body)
        except ValueError as exc:
            return self.answer(409, {"error": str(exc)})
        except (OSError, KeyError, subprocess.SubprocessError) as exc:
            return self.answer(503, {"error": str(exc)[:250]})
        self.answer(200, result)


if __name__ == "__main__":
    builds.initialize()
    for target, state in routes.items():
        for pool in state["pools"]:
            ensure(target, pool["snapshot"], pool["count"])
    threading.Thread(
        target=HTTPServer(("0.0.0.0", 8090), Public).serve_forever, daemon=True
    ).start()
    ThreadingHTTPServer(("0.0.0.0", 7070), Control).serve_forever()
