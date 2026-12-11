# Agent Notes

This file is for AI agents and automation helpers working on this repository.
The human-facing overview is in `README.md`.

## Project Purpose

This repository owns the Fluxzero-maintained, extension-only OCI image for the
PostgreSQL RUM extension, packaged for CloudNativePG Image Volume Extensions.

The important architectural rule: do not build or publish a full PostgreSQL
server image for production. The production artifact is a tiny `FROM scratch`
image that contains only:

```text
/share/extension/rum.control
/share/extension/rum--*.sql
/lib/rum.so
/licenses/*
```

CloudNativePG keeps using the upstream operand image. RUM is mounted as a
read-only image volume into the Postgres pod.

## Targets and local commands

Keep `pg18-bullseye` on linux/amd64. `pg18-trixie` requires both linux/amd64
and linux/arm64. See CONTRIBUTING.md for qualification and RELEASING.md
for the manual release procedure.

- Keep the literal CNPG build-stage FROM in each production Dockerfile as the
  single base pin, visible to MrPatch. Trixie requires a distro suffix and
  an OCI index digest.
- `versions/<target>.env` owns the package revision and checksums.
  `scripts/load-target.sh` selects the checksum by platform and derives the
  PostgreSQL version. Keep SQL, upstream and package versions separate.
- Run the following before committing meaningful changes. Use a new directory
  for the complete OCI qualification after changes to release logic.

```bash
for file in scripts/*.sh docker/*/*.sh; do bash -n "$file"; done
ruby -e 'require "yaml"; Dir[".github/**/*.yml"].sort.each { |f| YAML.load_file(f); puts "ok #{f}" }'
actionlint
./scripts/test-targets.sh
python3 -B -m unittest discover -s tests -v
./scripts/smoke-test.sh versions/pg18-bullseye.env
./scripts/test-bullseye-consumer.sh
PLATFORM=linux/amd64 ./scripts/smoke-test.sh versions/pg18-trixie.env
PLATFORM=linux/arm64 ./scripts/smoke-test.sh versions/pg18-trixie.env
```

## Smoke Test Semantics

The primary smoke test intentionally mimics the production CloudNativePG shape:

```text
docker run --mount type=image,source=<extension-image>,target=/extensions/rum,readonly
```

Inside the temporary PostgreSQL container it sets:

```text
extension_control_path = '/extensions/rum/share:$system'
dynamic_library_path = '/extensions/rum/lib:$libdir'
```

Require the actual platform and server version, SQL extension version, a
read-only mount, an executed RUM index scan, and the expected IDs before
and after writes and a PostgreSQL restart. Keep the 18.4 and 18.6 checks
against the published Bullseye digest separate from the current build.

Docker may print `Image mount is an experimental feature`; this is acceptable.
Do not replace the image-volume smoke test with a copy-only test. A copy-only
test can remain as a fallback, but it does not prove the production mount model.

`docker/pg18-bullseye/Dockerfile.smoke` is that fallback. It copies the
extension files into a temporary PostgreSQL image and checks basic DDL.

## Build Invariants

Keep both production Dockerfiles aligned with these invariants.

- The build stage is based on `BASE_IMAGE`.
- RUM comes from the PGDG Debian package, not from a fork or source checkout.
- The `.deb` package version is pinned by `RUM_PACKAGE_VERSION`.
- The downloaded `.deb` is verified against `RUM_PACKAGE_SHA256`.
- The final stage is `FROM scratch`.
- The final image contains only extension files and practical license metadata.
- OCI labels include PostgreSQL major/version/distro, RUM package version, and
  package SHA256.

Add a separate target for a different distribution or major. Trixie uses
the active signed PGDG suite. Check the full installed Debian version with
dpkg and compare the server binary version before and after the install.
Never upgrade PostgreSQL as a side effect of installing RUM.

## Tags and package updates

Use `scripts/image-tags.sh versions/<target>.env full-tags`. Keep the upstream
version first. Preserve the full Debian revision for Trixie and the established
Bullseye spelling. Never publish another target's tags on a Trixie change.

Use `scripts/check-rum-package.sh versions/<target>.env` for PGDG updates.
Update both Trixie checksums together only when package versions agree.
Run the full target qualification before committing a package change.

Do not fork `postgrespro/rum` unless Fluxzero explicitly needs to carry patches
or PGDG stops publishing the needed package. PGDG is the source of truth for the
production image today.

## Workflows

Retain the required `Build and smoke test` check across both targets.
Never publish on push or merge. Use the manual Release workflow on a
qualified main commit. Stage Trixie once, then test and promote that exact
index by digest. Preserve both manifests, SBOMs and provenance. Never
overwrite a release or candidate tag. Packaging revisions start at 1
without a suffix. Use -r2 and higher for subsequent packaging changes.
Record Bullseye only from the pinned historical digest and source commit.
Never update a Bullseye image tag as part of this procedure.

Keep the daily watcher on the release App with the repository selected in
the installation and Actions secrets `FLUXZERO_BOT_CLIENT_ID` and
`FLUXZERO_BOT_PRIVATE_KEY`. Limit token permissions to contents and pull
requests write on this repository. PRs made with GITHUB_TOKEN may skip the
required workflow. Keep separate Dependabot credentials out of Actions.

## Archived Target

Bullseye's PGDG packages are frozen in the official archive after EOL. Shared
`docker/pg18-bullseye/configure-pgdg.sh` prepares the source in both the Docker
build and package check, preserving signatures and SHA256 verification. A green
check is not evidence of ongoing security updates. Read COMPATIBILITY.md
before changing this target. A supported distro is a new
coordinated target; preserve existing Bullseye consumers until qualified.

Keep application settings, cluster configuration and upgrade evidence in
the consuming repositories. Use upstream CloudNativePG examples here.

## Git And Deployment Boundaries

Local commits are allowed when requested or when they make the work complete.
Do not push without explicit user permission. Do not create external releases,
publish GHCR images manually, or alter GitHub secrets without explicit approval.
