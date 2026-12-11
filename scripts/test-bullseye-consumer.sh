#!/usr/bin/env bash
# Exercise the published extension independently of any current rebuild.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
# shellcheck source=./versions/bullseye-release.env
source versions/bullseye-release.env
export PLATFORM=linux/amd64
extension="ghcr.io/fluxzero-io/postgresql-rum-cnpg-extension@${LEGACY_INDEX}"
docker pull --platform "${PLATFORM}" "${extension}"
for operand in "${LEGACY_CONSUMER}" "${LEGACY_BASE}"; do
  SMOKE_BASE_IMAGE="${operand}" ./scripts/image-volume-smoke-test.sh "${extension}" versions/pg18-bullseye.env
done
