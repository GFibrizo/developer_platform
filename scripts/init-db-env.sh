#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ -n "${PLATFORM_DB_PASSWORD:-}" ]; then exit 0; fi
if [ -f .env ]; then
    grep -Eq '^PLATFORM_DB_PASSWORD=.+' .env || {
        echo 'Set PLATFORM_DB_PASSWORD in the existing .env file.' >&2
        exit 1
    }
else
    umask 077
    set -C
    value=$(openssl rand -hex 32)
    printf 'PLATFORM_DB_PASSWORD=%s\n' "$value" > .env
fi
