#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

# Reconcile env-selected infrastructure before starting processes that connect
# to it. This prevents a confusing asyncio Connect call failed traceback when,
# for example, DOCKER_POSTGRES=true but its container is still stopped.
bash scripts/docker-services.sh up

set -a
. ./.env
set +a

pnpm --filter @intervona/shared build
exec turbo run dev --env-mode=loose
