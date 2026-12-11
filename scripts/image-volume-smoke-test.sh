#!/usr/bin/env bash
set -euo pipefail

image="${1:?Usage: scripts/image-volume-smoke-test.sh IMAGE [VERSION_FILE]}"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
version_file="${2:-versions/pg18-bullseye.env}"
[[ "${version_file}" == /* ]] || version_file="${repo_root}/${version_file}"
# shellcheck source=./scripts/load-target.sh
source "${repo_root}/scripts/load-target.sh"

operand="${SMOKE_BASE_IMAGE:-${BASE_IMAGE}}"
expected_version="${PG_VERSION}"
if [[ "${operand}" != "${BASE_IMAGE}" ]]; then
  [[ "${PG_DISTRO}" == bullseye && "${operand}" =~ ^ghcr\.io/cloudnative-pg/postgresql:(18\.[0-9]+)(@sha256:[0-9a-f]{64})?$ ]] ||
    invalid_target "unexpected consumer image ${operand}"
  expected_version="${BASH_REMATCH[1]}"
fi
# Docker image mounts can resolve the host variant even with --platform.
# For an OCI input, load just the selected manifest without converting it.
if [[ "${image}" == oci:* || "${image}" == oci-archive:* ]]; then
  tmp="$(mktemp -d)"
  trap 'rm -rf "${tmp}"' EXIT
  tag="$("${repo_root}/scripts/image-tags.sh" "${version_file}" immutable-tag)"
  local_image="localhost/postgresql-rum-cnpg-extension:${tag}-${platform#linux/}"
  skopeo --override-os linux --override-arch "${platform#linux/}" copy --preserve-digests \
    --digestfile "${tmp}/digest" "${image}" "oci-archive:${tmp}/selected.tar:${local_image}"
  docker load --input "${tmp}/selected.tar"
  image="${local_image}"
  actual="$(docker image inspect --platform "${platform}" --format '{{.Descriptor.Digest}}' "${image}")"
  [[ "${actual}" == "$(cat "${tmp}/digest")" ]] || invalid_target "manifest changed during import"
  "${repo_root}/scripts/inspect-image.sh" "${image}" "${version_file}"
fi

printf 'Testing %s on %s with %s (Docker host %s)\n' "${image}" "${platform}" "${operand}" "$(docker info --format '{{.Architecture}}')"

docker run --rm -i --platform "${platform}" --user postgres \
  --network none --cap-drop ALL --security-opt no-new-privileges \
  --mount "type=image,source=${image},target=/extensions/rum,readonly" \
  --env "PG_MAJOR=${PG_MAJOR}" --env "EXPECTED_VERSION=${expected_version}" \
  --env "EXPECTED_DISTRO=${PG_DISTRO}" --env "EXPECTED_ARCH=${platform#linux/}" \
  --env "RUM_SQL_VERSION=${RUM_SQL_VERSION}" \
  "${operand}" sh -s < "${repo_root}/scripts/test-mounted-rum.sh"
printf 'Image-volume smoke test passed for %s\n' "${image}"
