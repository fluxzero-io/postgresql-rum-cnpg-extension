#!/usr/bin/env bash
# Offline contract tests. Work on disposable copies so future package bumps stay testable.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[[ "$(scripts/image-tags.sh versions/pg18-trixie.env candidate-tag)" == "candidate-pg18-trixie-$(git rev-parse HEAD)" ]]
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
      -e 's/^PACKAGING_REVISION=.*/PACKAGING_REVISION=1/' \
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
reject scripts/image-tags.sh "$bull" candidate-tag
reject env PLATFORM=linux/ppc64le scripts/image-tags.sh "$trixie"
dockerfile=docker/pg18-trixie/Dockerfile
cp "$dockerfile" base
for edit in 's/postgresql:18\./postgresql:19./' 's/-standard-trixie/-standard-bookworm/' 's/@sha256:[0-9a-f]* AS build/ AS build/'; do
  sed "$edit" base > "$dockerfile"
  reject scripts/image-tags.sh "$trixie"
done
mv base "$dockerfile"

sed 's/^PACKAGING_REVISION=.*/PACKAGING_REVISION=02/' "$trixie" > invalid
mv invalid "$trixie"
reject scripts/image-tags.sh "$trixie"
sed 's/^PACKAGING_REVISION=.*/PACKAGING_REVISION=2/' "$trixie" > second
mv second "$trixie"
[[ "$(scripts/image-tags.sh "$trixie" immutable-tag)" == 1.3.15-2.pgdg13.1-pg18-trixie-r2 ]]
[[ "$(scripts/image-tags.sh "$trixie" full-tags | tail -1)" == *:pg18-trixie ]]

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
grep -Fxq 'PACKAGING_REVISION=1' "$trixie"
grep -Fxq 'RUM_UPSTREAM_VERSION=1.4.0' "$trixie"
for arch in amd64 arm64; do
  expected=1
  if [[ "$arch" == arm64 ]]; then expected=2; fi
  PLATFORM="linux/$arch" scripts/image-tags.sh "$trixie" env | grep -Fx "RUM_PACKAGE_SHA256=$(printf '%064d' "$expected")"
done
# A repeat check must keep a packaging revision. Changed bytes at the same
# version need investigation, even if only one architecture is affected.
sed 's/^PACKAGING_REVISION=.*/PACKAGING_REVISION=2/' "$trixie" > second
cp second "$trixie"
ARM_VERSION=1.4.0-1.pgdg13+1 scripts/check-rum-package.sh "$trixie"
cmp second "$trixie"
sed 's/^RUM_PACKAGE_SHA256_ARM64=.*/RUM_PACKAGE_SHA256_ARM64=ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff/' second > drift
cp drift "$trixie"
reject env ARM_VERSION=1.4.0-1.pgdg13+1 scripts/check-rum-package.sh "$trixie"
cmp drift "$trixie"
echo 'Target checks passed'
