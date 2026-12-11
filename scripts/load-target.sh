#!/usr/bin/env bash
# Sourced after repo_root and version_file are set by the caller.
: "${repo_root:?}" "${version_file:?}"
invalid_target() {
  printf 'Invalid RUM target %s: %s\n' "${version_file}" "$1" >&2
  exit 1
}

target="$(basename "${version_file}" .env)"
docker_dir="${repo_root}/docker/${target}"
platform="${PLATFORM:-linux/amd64}"
# shellcheck disable=SC2034 # The watcher and release builder use the complete list.
case "${target}:${platform}" in
  pg18-bullseye:linux/amd64) distro_id=11; architectures=(amd64) ;;
  pg18-trixie:linux/amd64|pg18-trixie:linux/arm64) distro_id=13; architectures=(amd64 arm64) ;;
  *) invalid_target "unsupported target or platform ${platform}" ;;
esac

unset PACKAGING_REVISION
# shellcheck disable=SC1090
source "${version_file}"
PACKAGING_REVISION="${PACKAGING_REVISION:-1}"
[[ "${PACKAGING_REVISION}" =~ ^[1-9][0-9]{0,5}$ ]] || invalid_target "invalid packaging revision"
[[ "${target}" == "pg${PG_MAJOR}-${PG_DISTRO}" && "${RUM_PACKAGE}" == "postgresql-${PG_MAJOR}-rum" ]] ||
  invalid_target "inconsistent major, distribution or package"

# The literal build-stage FROM is the single base pin and remains visible to update tools.
BASE_IMAGE="$(awk '$1 == "FROM" && $3 == "AS" && $4 == "build" { print $2 }' "${docker_dir}/Dockerfile")"
case "${PG_DISTRO}" in
  bullseye)
    suffix='(@sha256:[0-9a-f]{64})?'
    RUM_SQL_VERSION=1.3
    ;;
  trixie)
    suffix='-standard-trixie@sha256:[0-9a-f]{64}'
    case "${platform}" in
      linux/amd64) RUM_PACKAGE_SHA256="${RUM_PACKAGE_SHA256_AMD64}" ;;
      linux/arm64) RUM_PACKAGE_SHA256="${RUM_PACKAGE_SHA256_ARM64}" ;;
    esac
    ;;
esac
[[ "${BASE_IMAGE}" =~ ^ghcr\.io/cloudnative-pg/postgresql:(${PG_MAJOR}\.[0-9]+)${suffix}$ ]] ||
  invalid_target "unexpected PostgreSQL image ${BASE_IMAGE}"
# shellcheck disable=SC2034 # Read by callers.
PG_VERSION="${BASH_REMATCH[1]}"

[[ "${RUM_PACKAGE_VERSION}" =~ ^([0-9]+\.[0-9]+\.[0-9]+)-[0-9]+\.pgdg${distro_id}\+[0-9]+$ &&
   "${BASH_REMATCH[1]}" == "${RUM_UPSTREAM_VERSION}" &&
   "${RUM_SQL_VERSION}" =~ ^[0-9]+\.[0-9]+$ &&
   "${RUM_PACKAGE_SHA256}" =~ ^[a-f0-9]{64}$ ]] ||
  invalid_target "inconsistent RUM versions or checksum for ${platform}"
