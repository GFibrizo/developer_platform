#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
sh scripts/init-db-env.sh
export COMPOSE_PROJECT_NAME=${COMPOSE_PROJECT_NAME:-developer-platform-local}
# Preserve the exact Docker image identities pinned by existing snapshots. Retagging
# a new build may change the manifest digest even if the fixture source is unchanged.
for service in app41 app42; do
    image="$COMPOSE_PROJECT_NAME-$service:local"
    if ! docker image inspect "$image" >/dev/null 2>&1; then
        docker compose build --provenance=false "$service"
    fi
done
docker compose build api proxy portal runner
APP41_DIGEST=$(docker image inspect -f '{{.Id}}' "$COMPOSE_PROJECT_NAME-app41:local")
APP42_DIGEST=$(docker image inspect -f '{{.Id}}' "$COMPOSE_PROJECT_NAME-app42:local")
export APP41_DIGEST APP42_DIGEST
docker compose up --no-build --wait --wait-timeout 150
