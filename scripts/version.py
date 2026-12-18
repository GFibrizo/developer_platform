"""Check the shared stable version or prepare a single release increment."""

import argparse
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "backend/pyproject.toml"
API = ROOT / "backend/developer_platform/__init__.py"
PACKAGE = ROOT / "frontend/package.json"
LOCK = ROOT / "frontend/package-lock.json"


def increments(version):
    if not re.fullmatch(r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", version):
        raise SystemExit(
            f"Expected a stable MAJOR.MINOR.PATCH version, got {version!r}"
        )
    major, minor, patch = map(int, version.split("."))
    return {
        "patch": f"{major}.{minor}.{patch + 1}",
        "minor": f"{major}.{minor + 1}.0",
        "major": f"{major + 1}.0.0",
    }


def check():
    version = tomllib.loads(PROJECT.read_text())["project"]["version"]
    increments(version)
    lock = json.loads(LOCK.read_text())
    if (
        f'__version__ = "{version}"' not in API.read_text().splitlines()
        or json.loads(PACKAGE.read_text())["version"] != version
        or lock["version"] != version
        or lock["packages"][""]["version"] != version
    ):
        raise SystemExit("Backend, API, portal and lockfile versions must agree")
    return version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--bump", choices=["major", "minor", "patch"])
    action.add_argument("--base")
    action.add_argument("--tag")
    args = parser.parse_args()
    current = check()
    if (
        args.base
        and current != args.base
        and current not in increments(args.base).values()
    ):
        raise SystemExit(f"Invalid release increment from {args.base} to {current}")
    if args.tag is not None and args.tag != f"v{current}":
        raise SystemExit(f"Expected tag v{current}")
    if args.bump:
        new = increments(current)[args.bump]
        for path in (PROJECT, API):
            key = "version" if path == PROJECT else "__version__"
            path.write_text(
                path.read_text().replace(f'{key} = "{current}"', f'{key} = "{new}"', 1)
            )
        for path in (PACKAGE, LOCK):
            data = json.loads(path.read_text())
            data["version"] = new
            if path == LOCK:
                data["packages"][""]["version"] = new
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print(check())


if __name__ == "__main__":
    main()
