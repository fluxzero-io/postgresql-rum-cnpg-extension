#!/usr/bin/env bash
# Exercise the published extension on an existing 18.4 operand, independent of the build base.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PLATFORM=linux/amd64
export SMOKE_BASE_IMAGE=ghcr.io/cloudnative-pg/postgresql:18.4@sha256:6138f19539304b585c6cafd1af82ca407f184139459a8e06f0880df4556d3588
extension=ghcr.io/fluxzero-io/postgresql-rum-cnpg-extension:1.3.15-pgdg11.2-pg18-bullseye@sha256:99bca3a0109dce809f4ecc413981adec10020510bff1f093558365796c151a56
docker pull --platform "${PLATFORM}" "${extension}"
./scripts/image-volume-smoke-test.sh "${extension}" versions/pg18-bullseye.env
