"""Only local fixture repositories are accepted. Build one static binary per Git SHA."""

import gzip
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path("/data")
TEMPLATE = Path("/template")
REPOS = {
    "shipping-api": "Fulfillment",
    "inventory-api": "Fulfillment",
    "pricing-api": "Fulfillment",
    "metrics-api": "Platform",
    "reports-api": "Platform",
}
REGISTRY = "http://registry:5000/v2/local/"


def git(app, *args):
    if app not in REPOS:
        raise ValueError("Unknown local repository")
    return (
        subprocess.check_output(["git", *args], cwd=ROOT / app, timeout=15)
        .decode()
        .strip()
    )


def initialize():
    for app in REPOS:
        folder = ROOT / app
        if not folder.exists():
            shutil.copytree(TEMPLATE, folder)
            git(app, "init", "-b", "main")
            git(app, "config", "user.name", "Fixture")
            git(app, "config", "user.email", "local@example.invalid")
            git(app, "add", ".")
            git(app, "commit", "-m", "Initial HTTP service")


def merge(app, broken=False):
    branch = "fixture-" + os.urandom(4).hex()
    git(app, "checkout", "-b", branch)
    (ROOT / app / "version.txt").write_text("invalid version!" if broken else branch)
    git(app, "add", "version.txt")
    git(app, "commit", "--allow-empty", "-m", "Change fixture version")
    git(app, "checkout", "main")
    git(app, "merge", "--no-ff", branch, "-m", "Merge fixture update")
    print(git(app, "rev-parse", "main"))


def inspect(app):
    sha = git(app, "rev-parse", "refs/heads/main")
    if (
        git(app, "show", sha + ":Dockerfile")
        != (TEMPLATE / "Dockerfile").read_text().strip()
    ):
        raise ValueError("Dockerfile must use the trusted static server template")
    return sha


def digest(payload):
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def put_blob(base, kind, payload):
    descriptor = {"mediaType": kind, "size": len(payload), "digest": digest(payload)}
    with urlopen(
        Request(base + "blobs/uploads/", method="POST", data=b""), timeout=10
    ) as response:
        location = response.headers["Location"]
    if not location.startswith(base):
        raise ValueError("Unexpected registry destination")
    with urlopen(
        Request(
            location
            + ("&" if "?" in location else "?")
            + "digest="
            + descriptor["digest"],
            method="PUT",
            data=payload,
            headers={"Content-Type": "application/octet-stream"},
        ),
        timeout=20,
    ) as response:
        if response.headers.get("Docker-Content-Digest") != descriptor["digest"]:
            raise ValueError("Invalid published layer")
    return descriptor


def manifest(app, pin):
    if app not in REPOS or not re.fullmatch(r"sha256:[0-9a-f]{64}", pin):
        raise ValueError("Unknown artifact")
    with urlopen(
        Request(
            REGISTRY + app + "/manifests/" + pin,
            headers={"Accept": "application/vnd.oci.image.manifest.v1+json"},
        ),
        timeout=5,
    ) as response:
        data = response.read()
    if digest(data) != pin:
        raise ValueError("Registry manifest mismatch")
    return json.loads(data)


def build(app, sha):
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid revision")
    if (
        git(app, "show", sha + ":main.go") != (TEMPLATE / "main.go").read_text().strip()
        or git(app, "show", sha + ":Dockerfile")
        != (TEMPLATE / "Dockerfile").read_text().strip()
    ):
        raise ValueError("Only the bundled Git template can run locally")
    version = git(app, "show", sha + ":version.txt")
    if not re.fullmatch("[a-z0-9-]{1,40}", version):
        raise ValueError("The Git fixture has an invalid version")
    base = REGISTRY + app + "/"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "main.go").write_text(git(app, "show", sha + ":main.go"))
        subprocess.run(
            [
                "go",
                "build",
                "-trimpath",
                "-ldflags",
                "-s -w -X main.version=" + version,
                "-o",
                "server",
                "main.go",
            ],
            cwd=folder,
            check=True,
            timeout=60,
        )
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as tar:
            info = tarfile.TarInfo("server")
            info.size = (folder / "server").stat().st_size
            info.mode = 0o755
            with (folder / "server").open("rb") as f:
                tar.addfile(info, f)
    layer = raw.getvalue()
    kind = "application/vnd.oci.image."
    cfg = encode(
        {
            "architecture": {"aarch64": "arm64", "x86_64": "amd64"}[platform.machine()],
            "os": "linux",
            "config": {
                "Entrypoint": ["/server"],
                "Labels": {"org.opencontainers.image.revision": sha},
            },
            "rootfs": {"type": "layers", "diff_ids": [digest(layer)]},
        }
    )
    doc = encode(
        {
            "schemaVersion": 2,
            "mediaType": kind + "manifest.v1+json",
            "config": put_blob(base, kind + "config.v1+json", cfg),
            "layers": [
                put_blob(
                    base,
                    kind + "layer.v1.tar+gzip",
                    gzip.compress(layer, compresslevel=2, mtime=0),
                )
            ],
        }
    )
    with urlopen(
        Request(
            base + "manifests/" + sha,
            method="PUT",
            data=doc,
            headers={"Content-Type": kind + "manifest.v1+json"},
        ),
        timeout=10,
    ) as r:
        if r.headers["Docker-Content-Digest"] != digest(doc):
            raise ValueError("Failed to verify digest")
    manifest(app, digest(doc))
    return digest(doc)


def executable(app, pin):
    path = ROOT / pin[7:]
    if not path.exists():
        desc = manifest(app, pin)["layers"][0]
        with urlopen(
            REGISTRY + app + "/blobs/" + desc["digest"], timeout=10
        ) as response:
            content = response.read()
        if digest(content) != desc["digest"]:
            raise ValueError("Image layer mismatch")
        with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tar:
            binary = tar.extractfile("server").read()
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(binary)
        tmp.chmod(0o755)
        tmp.replace(path)
    return path


if __name__ == "__main__":
    merge(sys.argv[1], "--broken" in sys.argv)
