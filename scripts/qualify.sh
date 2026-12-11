#!/usr/bin/env bash
# Build each platform once, test that export, then assemble a local OCI image layout.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
version_file="${1:?Usage: scripts/qualify.sh VERSION_FILE NEW_OUTPUT_DIRECTORY}"
output="${2:?Specify a new directory for the qualified OCI image}"
[[ "${version_file}" == /* ]] || version_file="${repo_root}/${version_file}"
# shellcheck source=./scripts/load-target.sh
source "${repo_root}/scripts/load-target.sh"
[[ ! -e "${output}" ]] || invalid_target "output already exists: ${output}"

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
tag="$("${repo_root}/scripts/image-tags.sh" "${version_file}" immutable-tag)"
for arch in "${architectures[@]}"; do
  # Separate local tags avoid Docker resolving a mount to the host's architecture.
  image="${IMAGE_REPOSITORY}:${tag}-${arch}"
  PLATFORM="linux/${arch}" LOCAL_IMAGE="${image}" OCI_ARCHIVE="${work}/${arch}.tar" \
    "${repo_root}/scripts/smoke-test.sh" "${version_file}"
  docker image inspect --platform "linux/${arch}" --format '{{.Descriptor.Digest}}' "${image}" > "${work}/${arch}.digest"
done

python3 "${repo_root}/scripts/assemble-index.py" "${work}" "${output}" "${architectures[@]}"
