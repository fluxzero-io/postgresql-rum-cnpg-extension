#!/usr/bin/env bash
# Offline contract tests. Work on disposable copies so future package bumps stay testable.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
tmp="$(mktemp -d)"
trap 'rm -rf "${tmp}"' EXIT
cp -R scripts versions docker "${tmp}/"
cd "${tmp}"
export PLATFORM=linux/amd64
bull=versions/pg18-bullseye.env
trixie=versions/pg18-trixie.env
reject() {
  if "$@" >/dev/null 2>&1; then
    echo "Expected failure: $*" >&2
    exit 1
  fi
}

# Fix only the test inputs, independent of the current upstream package.
fixture() {
  sed -e "s/^RUM_PACKAGE_VERSION=.*/RUM_PACKAGE_VERSION=1.3.15-$2/" \
      -e 's/^RUM_UPSTREAM_VERSION=.*/RUM_UPSTREAM_VERSION=1.3.15/' "$1" > fixture.env
  mv fixture.env "$1"
}
fixture "$bull" 1.pgdg11+2
fixture "$trixie" 2.pgdg13+1
[[ "$(scripts/image-tags.sh "$bull" immutable-tag)" == 1.3.15-pgdg11.2-pg18-bullseye ]]
[[ "$(scripts/image-tags.sh "$trixie" immutable-tag)" == 1.3.15-2.pgdg13.1-pg18-trixie ]]
for file in "$bull" "$trixie"; do
  tags="$(scripts/image-tags.sh "$file" full-tags)"
  [[ "$(grep -c -- "[-:]$(basename "$file" .env)$" <<< "$tags")" == 3 ]]
done
reject env PLATFORM=linux/arm64 scripts/image-tags.sh "$bull"
reject env PLATFORM=linux/ppc64le scripts/image-tags.sh "$trixie"
dockerfile=docker/pg18-trixie/Dockerfile
cp "$dockerfile" base
for edit in 's/postgresql:18\./postgresql:19./' 's/-standard-trixie/-standard-bookworm/' 's/@sha256:[0-9a-f]* AS build/ AS build/'; do
  sed "$edit" base > "$dockerfile"
  reject scripts/image-tags.sh "$trixie"
done
mv base "$dockerfile"

# Feed the real watcher complete, incomplete, and temporarily skewed PGDG results.
cat > docker-stub <<'STUB'
#!/usr/bin/env bash
case "$*" in
  *linux/amd64*) printf '1.4.0-1.pgdg13+1 %064d\n' 1 ;;
  *linux/arm64*) printf '%s %064d\n' "$ARM_VERSION" 2 ;;
  *) exit 1 ;;
esac
STUB
mkdir bin
mv docker-stub bin/docker
chmod +x bin/docker
export PATH="$tmp/bin:$PATH"
cp "$trixie" initial
for version in '' 1.3.15-2.pgdg13+1; do
  reject env ARM_VERSION="$version" scripts/check-rum-package.sh "$trixie"
  cmp initial "$trixie"
done
ARM_VERSION=1.4.0-1.pgdg13+1 scripts/check-rum-package.sh "$trixie"
grep -Fxq 'RUM_UPSTREAM_VERSION=1.4.0' "$trixie"
for arch in amd64 arm64; do
  expected=1
  if [[ "$arch" == arm64 ]]; then expected=2; fi
  PLATFORM="linux/$arch" scripts/image-tags.sh "$trixie" env | grep -Fx "RUM_PACKAGE_SHA256=$(printf '%064d' "$expected")"
done
[[ "$(scripts/publication-targets.sh pg18-trixie)" == pg18-trixie ]]
reject scripts/publication-targets.sh latest
[[ "$(scripts/publication-targets.sh <<< "docker/pg18-trixie/Dockerfile")" == pg18-trixie ]]
[[ "$(scripts/publication-targets.sh <<< "$bull")" == pg18-bullseye ]]
[[ "$(scripts/publication-targets.sh <<< "scripts/load-target.sh")" == "" ]]
[[ "$(printf '%s\n' "$bull" "$trixie" "$bull" | scripts/publication-targets.sh)" == $'pg18-bullseye\npg18-trixie' ]]
echo 'Target checks passed'
