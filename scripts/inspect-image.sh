#!/usr/bin/env bash
set -euo pipefail

image="${1:?Usage: scripts/inspect-image.sh IMAGE [VERSION_FILE]}"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
version_file="${2:-versions/pg18-bullseye.env}"
[[ "${version_file}" == /* ]] || version_file="${repo_root}/${version_file}"
# shellcheck source=./scripts/load-target.sh
source "${repo_root}/scripts/load-target.sh"

inspect() {
  docker image inspect --platform "${platform}" --format "$1" "${image}"
}
check_label() {
  local actual
  actual="$(inspect "{{ index .Config.Labels \"$1\" }}")"
  printf '%s=%s\n' "$1" "${actual}"
  [[ "${actual}" == "$2" ]] || { echo "Expected $1=$2" >&2; exit 1; }
}

printf 'Image: %s (%s)\n' "${image}" "$(inspect '{{.Descriptor.Digest}}')"
[[ "$(inspect '{{.Os}}/{{.Architecture}}')" == "${platform}" ]]
check_label io.cloudnativepg.image.base.pgmajor "${PG_MAJOR}"
check_label io.cloudnativepg.image.base.version "${PG_VERSION}"
check_label io.cloudnativepg.image.base.os "${PG_DISTRO}"
check_label io.cloudnativepg.image.sql.version "${RUM_PACKAGE_VERSION}"
check_label io.cloudnativepg.image.sql.package_sha256 "${RUM_PACKAGE_SHA256}"
if [[ "${PG_DISTRO}" == trixie ]]; then
  check_label io.fluxzero.rum.upstream-version "${RUM_UPSTREAM_VERSION}"
  check_label io.fluxzero.rum.extension-version "${RUM_SQL_VERSION}"
fi

container_id="$(docker create --platform "${platform}" "${image}" /noop)"
trap 'docker rm "${container_id}" >/dev/null' EXIT
# docker export includes runtime placeholders in addition to the scratch layers.
files="$(docker export "${container_id}" | tar -tf -)"
printf '%s\n' "${files}"
while IFS= read -r file; do
  case "${file}" in
    .dockerenv|dev/|dev/console|dev/pts/|dev/shm/|etc/|etc/hostname|etc/hosts|etc/mtab|etc/resolv.conf|proc/|sys/) ;;
    lib/|lib/rum.so|licenses/|licenses/copyright|licenses/changelog*|share/|share/extension/|share/extension/rum.control|share/extension/rum--*.sql) ;;
    *) echo "Unexpected image entry: ${file}" >&2; exit 1 ;;
  esac
done <<< "${files}"
for file in lib/rum.so licenses/copyright share/extension/rum.control "share/extension/rum--${RUM_SQL_VERSION}.sql"; do
  grep -Fxq "${file}" <<< "${files}"
done
