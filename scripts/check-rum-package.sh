#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
version_file="${1:-versions/pg18-bullseye.env}"
[[ "${version_file}" == /* ]] || version_file="${repo_root}/${version_file}"
# shellcheck source=./scripts/load-target.sh
source "${repo_root}/scripts/load-target.sh"

# Never update one architecture ahead of the others, even when PLATFORM is set.
candidate_version=
amd64_sha=
arm64_sha=
for arch in "${architectures[@]}"; do
  metadata="$(docker run --rm -i --platform "linux/${arch}" --user root \
    --mount "type=bind,source=${docker_dir}/configure-pgdg.sh,target=/tmp/configure-pgdg.sh,readonly" \
    --env "RUM_PACKAGE=${RUM_PACKAGE}" --env "PINNED=${RUM_PACKAGE_VERSION}" \
    --env "ARCH=${arch}" "${BASE_IMAGE}" sh -eu -s <<'CHECK'
test "$(dpkg --print-architecture)" = "$ARCH"
sh /tmp/configure-pgdg.sh
apt-get -o APT::Update::Error-Mode=any update >&2
candidate="$(apt-cache policy "$RUM_PACKAGE" | awk '/Candidate:/ {print $2; exit}')"
test -n "$candidate" && test "$candidate" != "(none)" || exit 1
if ! dpkg --compare-versions "$candidate" ge "$PINNED"; then
  echo "Refusing PGDG downgrade on $ARCH from $PINNED to $candidate" >&2
  exit 1
fi
package="$(apt-cache show "$RUM_PACKAGE=$candidate")"
test "$(echo "$package" | awk '/^Architecture:/ {print $2}')" = "$ARCH"
sha="$(echo "$package" | awk '/^SHA256:/ {print $2}')"
printf '%s %s\n' "$candidate" "$sha"
CHECK
)"
  [[ "${metadata}" =~ ^([0-9]+\.[0-9]+\.[0-9]+-[0-9]+\.pgdg${distro_id}\+[0-9]+)\ ([0-9a-f]{64})$ ]] ||
    invalid_target "invalid PGDG metadata for ${arch}: ${metadata}"
  version="${BASH_REMATCH[1]}"
  checksum="${BASH_REMATCH[2]}"
  printf '%s linux/%s: %s (%s)\n' "${target}" "${arch}" "${version}" "${checksum}"
  [[ -z "${candidate_version}" || "${candidate_version}" == "${version}" ]] ||
    invalid_target "PGDG candidates differ by architecture"
  candidate_version="${version}"
  case "${arch}" in
    amd64) amd64_sha="${checksum}" ;;
    arm64) arm64_sha="${checksum}" ;;
  esac
done

# Stage a complete, validated file on the same filesystem for an atomic rename.
tmp_dir="$(mktemp -d "$(dirname "${version_file}")/.pgdg.XXXXXXXX")"
trap 'rm -rf "${tmp_dir}"' EXIT
updated="${tmp_dir}/${target}.env"
if [[ "${candidate_version}" != "${RUM_PACKAGE_VERSION}" ]]; then
  PACKAGING_REVISION=1
fi
sed -e "s/^RUM_PACKAGE_VERSION=.*/RUM_PACKAGE_VERSION=${candidate_version}/" \
    -e "s/^RUM_UPSTREAM_VERSION=.*/RUM_UPSTREAM_VERSION=${candidate_version%%-*}/" \
    -e "s/^PACKAGING_REVISION=.*/PACKAGING_REVISION=${PACKAGING_REVISION}/" \
    -e "s/^RUM_PACKAGE_SHA256=.*/RUM_PACKAGE_SHA256=${amd64_sha}/" \
    -e "s/^RUM_PACKAGE_SHA256_AMD64=.*/RUM_PACKAGE_SHA256_AMD64=${amd64_sha}/" \
    -e "s/^RUM_PACKAGE_SHA256_ARM64=.*/RUM_PACKAGE_SHA256_ARM64=${arm64_sha}/" \
    "${version_file}" > "${updated}"
for arch in "${architectures[@]}"; do
  PLATFORM="linux/${arch}" "${repo_root}/scripts/image-tags.sh" "${updated}" full-tags >/dev/null
done
if cmp -s "${version_file}" "${updated}"; then
  echo "RUM package metadata is current for ${target}"
elif [[ "${candidate_version}" == "${RUM_PACKAGE_VERSION}" ]]; then
  invalid_target "checksum changed for unchanged PGDG version ${candidate_version}. Investigate before updating pins."
else
  mv "${updated}" "${version_file}"
  "${repo_root}/scripts/image-tags.sh" "${version_file}" full-tags
fi
