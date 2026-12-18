#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME="platform-drill-$$"
export PORTAL_PORT=3310 API_PORT=8310 ROUTE_PORT=8311 APP_PORT=8312
export LOCAL_PORTAL="http://127.0.0.1:$PORTAL_PORT"
cleanup(){
    docker compose down --volumes --timeout 4
    for image in portal:latest proxy:latest app41:local app42:local runner:latest; do
        docker image rm "$COMPOSE_PROJECT_NAME-$image" >/dev/null 2>&1 || true
    done
}
trap cleanup EXIT
sh scripts/up.sh
# Reopen a seeded volume without changing either immutable image reference.
sh scripts/up.sh
python3 scripts/check-rollouts.py
(cd frontend && npm run test:e2e -- home.spec.ts imports.spec.ts && npm run test:e2e -- local.spec.ts)
