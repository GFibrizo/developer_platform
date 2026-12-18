#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export NEXT_TELEMETRY_DISABLED=1
export PLATFORM_API=http://127.0.0.1:8100
unset LOCAL_PORTAL PLATFORM_MODE
node --test tests/rollouts.test.cjs
(cd backend && .venv/bin/python -m unittest discover -s tests)
schema=$(mktemp)
trap 'rm -f "$schema"' EXIT
(cd backend && .venv/bin/python -c 'from developer_platform.api import app; import json; print(json.dumps(app.openapi()))') | frontend/node_modules/.bin/openapi-typescript -o "$schema"
cmp "$schema" frontend/src/lib/schema.ts
(cd backend && PLATFORM_MODE=local DATABASE_URL=postgresql+psycopg://localhost/workspace .venv/bin/python -c 'from developer_platform.local_api import app; import json; print(json.dumps(app.openapi()))') | frontend/node_modules/.bin/openapi-typescript -o "$schema"
cmp "$schema" frontend/src/lib/local-schema.ts
cd frontend
npm run typecheck
npm run build
npm run test:e2e
