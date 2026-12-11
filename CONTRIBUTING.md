# Contributing

Send changes through a pull request. Keep the final image extension-only.
Use a new target for a different distribution or PostgreSQL major. Keep
the literal build-stage `FROM` in each Dockerfile as the single build base
pin and keep PGDG package versions and checksums in `versions/<target>.env`.

## Run the checks

Use Bash, Python 3, Docker with Buildx, the containerd image store and
read-only image mounts, Skopeo and jq. Run the scripts from the repository
root. Install emulation for any non-native platform. On Apple Silicon,
Docker Desktop runs arm64 natively and emulates amd64.

```bash
./scripts/test-targets.sh
python3 -B -m unittest discover -s tests -v
actionlint
shellcheck -e SC1091 scripts/*.sh docker/*/*.sh
./scripts/smoke-test.sh versions/pg18-bullseye.env
./scripts/test-bullseye-consumer.sh
PLATFORM=linux/amd64 ./scripts/smoke-test.sh versions/pg18-trixie.env
PLATFORM=linux/arm64 ./scripts/smoke-test.sh versions/pg18-trixie.env
```

The published Bullseye test pulls by digest and checks 18.4 and 18.6.
Docker may warn that image mounts are experimental. A copy-only test
cannot replace the mount test.

## Qualify a complete index locally

```bash
out="$(mktemp -d)"
./scripts/qualify.sh versions/pg18-bullseye.env "$out/bullseye"
./scripts/qualify.sh versions/pg18-trixie.env "$out/trixie"
digest="$(jq -er '.manifests[0].digest' "$out/trixie/index.json")"
python3 -B scripts/release.py preview pg18-trixie --layout "$out/trixie" --digest "$digest"
```

Each Buildx export includes SLSA v1 provenance and an SPDX SBOM. The script
compares the tested manifest digest to the export, verifies the blobs and
attestation subjects and combines the unchanged manifests. The preview
checks labels and the pinned operand against the source checkout. A later
build can have a different index digest.

To rerun a test without rebuilding, pass `oci:/path/to/layout` or
`oci-archive:/path/to/image.tar`. This selects the requested manifest
explicitly. With a multi-platform Docker tag, the mount can otherwise
select the host library under emulation.

```bash
PLATFORM=linux/amd64 ./scripts/image-volume-smoke-test.sh "oci:$out/trixie" versions/pg18-trixie.env
PLATFORM=linux/arm64 ./scripts/image-volume-smoke-test.sh "oci:$out/trixie" versions/pg18-trixie.env
```

## Automation and updates

**Build and smoke test** is the required check for pull requests. It also
runs on `main` and on manual dispatch. It runs the contract and release
tests, qualifies both targets and checks the published Bullseye digest.
The x64 CI runner emulates arm64. Release verification uses native runners
for both architectures. CI never publishes an image.

**Check RUM package** checks signed PGDG metadata daily for each target.
The jobs use separate PR branches. The Trixie job requires the same package
version on both platforms before updating both checksum pins together.
Review SQL version changes separately. Run the same check locally to update
the corresponding version file.

```bash
./scripts/check-rum-package.sh versions/pg18-trixie.env
./scripts/check-rum-package.sh versions/pg18-bullseye.env
```

Qualify the full target after any change. Investigate checksum changes for
an unchanged package before accepting them. MrPatch tracks the two build
bases separately and excludes major version updates. See the
[release procedure](RELEASING.md) before changing a packaging revision.
