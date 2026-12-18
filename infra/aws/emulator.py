"""Run AWS Emulator and its SDK in one disposable loopback-only container."""

import configparser
import os
import socket
import ssl
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

import boto3
from botocore.config import Config

VERSION = "1.0.1289"
REGION = "us-east-1"
ENDPOINT = "https://127.0.0.1:9297"
STATE = Path("/tmp/home/.aws/emulator/9297")


def check_network():
    # Docker Desktop can list dormant tunnel devices even with --network none.
    enabled = {
        name
        for _, name in socket.if_nameindex()
        if int(Path("/sys/class/net", name, "flags").read_text(), 16) & 1
    }
    if enabled != {"lo"}:
        raise RuntimeError("Use the test container with --network none")


def isolate():
    check_network()
    for key in list(os.environ):
        if key.upper().startswith(
            ("AWS_", "BOTO", "EMULATOR_")
        ) or key.lower().endswith("_proxy"):
            del os.environ[key]
    os.environ.update(
        HOME="/tmp/home",
        AWS_SHARED_CREDENTIALS_FILE="/dev/null",
        AWS_CONFIG_FILE="/dev/null",
        BOTO_CONFIG="/dev/null",
        AWS_EC2_METADATA_DISABLED="true",
        AWS_DISABLE_HOST_PREFIX_INJECTION="true",
    )


def client(service):
    # No default session, discovery chain, external profiles or configurable host.
    check_network()
    keys = configparser.RawConfigParser()
    with (STATE / "emulator_credentials").open() as stream:
        keys.read_file(stream)
    creds = keys["default"]
    if not creds.get("aws_access_key_id") or not creds.get("aws_secret_access_key"):
        raise RuntimeError("Emulator credentials missing")
    ca = STATE / "ca.pem"
    ssl.create_default_context(cafile=ca)
    session = boto3.Session(
        region_name=REGION,
        aws_access_key_id=creds["aws_access_key_id"],
        aws_secret_access_key=creds["aws_secret_access_key"],
        aws_session_token=creds.get("aws_session_token"),
    )
    return session.client(
        service,
        endpoint_url=ENDPOINT,
        verify=str(ca),
        config=Config(
            proxies={},
            connect_timeout=2,
            read_timeout=5,
            retries={"total_max_attempts": 1},
            inject_host_prefix=False,
            ignore_configured_endpoint_urls=True,
        ),
    )


@contextmanager
def running():
    isolate()
    version = subprocess.check_output(["aws-emulator", "--version"], text=True)
    if "Version: " + VERSION not in version.splitlines():
        raise RuntimeError("Unexpected AWS Emulator version")
    process = subprocess.Popen(
        [
            "aws-emulator",
            "--bind",
            "127.0.0.1",
            "--port",
            "9297",
            "--auth",
            "on",
            "--telemetry",
            "off",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(120):
            if process.poll() is not None:
                raise RuntimeError("Emulator exited during startup")
            try:
                tls = ssl.create_default_context(cafile=STATE / "ca.pem")
                opener = build_opener(ProxyHandler({}), HTTPSHandler(context=tls))
                with opener.open(ENDPOINT + "/__admin/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except (OSError, URLError):
                pass
            time.sleep(0.15)
        else:
            raise TimeoutError("Emulator unavailable on loopback")
        yield
    finally:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
