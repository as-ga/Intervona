#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

# Start dependencies before launching the app.
bash scripts/docker-services.sh up

set -a
. ./.env
set +a

pnpm --filter @intervona/shared build
exec turbo run dev --env-mode=loose
