#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/.." && pwd)"
version_file="${1:-${repo_root}/versions/pg18-bullseye.env}"

if [[ "${version_file}" != /* ]]; then
  version_file="${repo_root}/${version_file}"
fi

# shellcheck disable=SC1090
source "${repo_root}/scripts/load-target.sh"

immutable_tag="$("${script_dir}/image-tags.sh" "${version_file}" immutable-tag)"
local_tag="${immutable_tag}"
if [[ "${PG_DISTRO}" == trixie ]]; then
  local_tag="${immutable_tag}-${platform#linux/}"
fi
local_image="${LOCAL_IMAGE:-postgresql-rum-cnpg-extension:${local_tag}}"

output=(--load)
if [[ -n "${OCI_ARCHIVE:-}" ]]; then
  output=(--output "type=oci,dest=${OCI_ARCHIVE}" --provenance=true
    --sbom=generator=docker.io/docker/buildkit-syft-scanner@sha256:a190379321cf51fba8c284a1834555b55e7bf58d577d574db23370461defc430
    --label "org.opencontainers.image.revision=$(git -C "${repo_root}" rev-parse HEAD)"
    --label "org.opencontainers.image.version=${immutable_tag}")
fi

printf 'Building extension image %s for %s\n' "${local_image}" "${platform}"
docker buildx build \
  --platform "${platform}" \
  "${output[@]}" \
  --build-arg "PG_MAJOR=${PG_MAJOR}" \
  --build-arg "PG_VERSION=${PG_VERSION}" \
  --build-arg "PG_DISTRO=${PG_DISTRO}" \
  --build-arg "RUM_PACKAGE=${RUM_PACKAGE}" \
  --build-arg "RUM_PACKAGE_VERSION=${RUM_PACKAGE_VERSION}" \
  --build-arg "RUM_PACKAGE_SHA256=${RUM_PACKAGE_SHA256}" \
  --build-arg "RUM_UPSTREAM_VERSION=${RUM_UPSTREAM_VERSION}" \
  --build-arg "RUM_SQL_VERSION=${RUM_SQL_VERSION}" \
  -t "${local_image}" \
  -f "${docker_dir}/Dockerfile" \
  "${docker_dir}"
if [[ -n "${OCI_ARCHIVE:-}" ]]; then
  docker load --input "${OCI_ARCHIVE}"
fi

"${script_dir}/inspect-image.sh" "${local_image}" "${version_file}"

"${script_dir}/image-volume-smoke-test.sh" "${local_image}" "${version_file}"

printf 'Smoke test passed for %s\n' "${local_image}"
