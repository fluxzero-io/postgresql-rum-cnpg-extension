# PostgreSQL RUM CloudNativePG Extension Image

This repository packages RUM as a read-only [CloudNativePG Image Volume Extension](https://cloudnative-pg.io/docs/1.30/imagevolume_extensions/).
PostgreSQL runs in its upstream CNPG operand. The extension image starts
`FROM scratch` and contains only the following files.

```text
/share/extension/rum.control
/share/extension/rum--*.sql
/lib/rum.so
/licenses/*
```

## Build targets

| Target | CNPG build base | Platforms | PGDG package `postgresql-18-rum` | SQL version |
| --- | --- | --- | --- | --- |
| [pg18-trixie](versions/pg18-trixie.env) | [18.7-standard-trixie, pinned by OCI index digest](docker/pg18-trixie/Dockerfile) | linux/amd64, linux/arm64 | `1.3.15-2.pgdg13+1` | 1.3 |
| [pg18-bullseye](versions/pg18-bullseye.env) | [18.6](docker/pg18-bullseye/Dockerfile) | linux/amd64 | `1.3.15-1.pgdg11+2` | 1.3 |

The literal build-stage `FROM` is the only base pin. The target loader derives
the PostgreSQL version and validates the major, distribution, platform and
PGDG revision. Both packages have upstream version 1.3.15. The Trixie build
reads the active PGDG suite with the signing key in the pinned operand. It
verifies the architecture-specific SHA-256 and package metadata before
installing exactly the downloaded file with `dpkg -i`.

The Trixie package requires `postgresql-18 (>> 18.7)`. The full Debian
version `18.7-1.pgdg13+5` satisfies that comparison. The build checks both
the package version and the server binary before and after installation and
fails if either changes. An incompatible package needs a reviewed base update.
The smoke test checks the SQL extension version separately.

## Tags and artifact identity

Run `./scripts/image-tags.sh versions/pg18-trixie.env full-tags` to see the
three references under `ghcr.io/fluxzero-io/postgresql-rum-cnpg-extension`.

| Target | Package revision | Upstream release | Rolling |
| --- | --- | --- | --- |
| Trixie | `1.3.15-2.pgdg13.1-pg18-trixie` | `1.3.15-pg18-trixie` | `pg18-trixie` |
| Bullseye | `1.3.15-pgdg11.2-pg18-bullseye` | `1.3.15-pg18-bullseye` | `pg18-bullseye` |

Trixie preserves the complete Debian revision and replaces `+` with `.`.
Bullseye retains its original tag spelling. Package tags do not encode base
image changes. For qualification and promotion, pin the released **extension
index digest** and record the selected platform manifest as well. The operand
index and the package checksum identify different inputs. Use the same
extension digest across downstream tests and rollout without rebuilding.

## Local qualification

Use Bash, Python 3, Docker with Buildx, the containerd image store and support
for read-only image mounts. The full qualification needs native execution or
emulation for each platform. Docker Desktop on Apple Silicon runs arm64
natively and emulates amd64. The Ubuntu x64 CI runner runs amd64 natively and
uses QEMU for arm64.

```bash
./scripts/test-targets.sh
./scripts/smoke-test.sh versions/pg18-bullseye.env
./scripts/test-bullseye-consumer.sh
PLATFORM=linux/amd64 ./scripts/smoke-test.sh versions/pg18-trixie.env
PLATFORM=linux/arm64 ./scripts/smoke-test.sh versions/pg18-trixie.env
```

The consumer test uses the published Bullseye extension and one PostgreSQL
18.4 reference, both by digest. It does not inspect a live cluster. For
another Bullseye consumer, set `SMOKE_BASE_IMAGE` to a numeric CNPG PostgreSQL
18 tag, optionally followed by its digest, when running the Bullseye smoke test.

The image check verifies the file list and OCI labels. The database test
mounts the image with `--mount type=image,source=...,target=/extensions/rum,readonly`
and verifies the read-only mount and the absence of a built-in RUM copy.
The temporary server listens on a local socket with the following settings.

```text
extension_control_path = '/extensions/rum/share:$system'
dynamic_library_path = '/extensions/rum/lib:$libdir'
```

The test creates the extension, loads 10,000 rows and builds a
`rum_tsvector_ops` index. It requires an executed index scan in
`EXPLAIN ANALYZE` and checks exact IDs before changes, after updates, a
delete and an insert, and again after a PostgreSQL restart. Docker may warn
that image mounts are experimental. The legacy Bullseye copy-only Dockerfile
is a diagnostic fallback and cannot qualify an image.

To create the same local OCI layout as CI, supply a new output directory.
This runs all required builds and smoke tests for the selected target.

```bash
out="$(mktemp -d)"
./scripts/qualify.sh versions/pg18-trixie.env "$out/trixie"
skopeo inspect --raw "oci:$out/trixie"
```

Each Buildx export includes provenance and an SPDX SBOM. Qualification loads
each export under a separate local architecture tag, matches the tested
manifest digest to the export, verifies its attestations and combines those
unchanged manifests into a single index. The command prints the local index
and per-platform digests. A future CI build can have different digests.

### Reuse an existing index locally

Under emulation, Docker Desktop may mount the host library from a multi-platform
tag even when the operand uses `--platform`. The test checks the ELF architecture
of the mounted library. Pass an OCI layout or archive to select one manifest
with Skopeo, preserve its digest and load it under a local platform-specific
tag. This also lets a downstream test reuse the same binaries without a build.

```bash
PLATFORM=linux/amd64 ./scripts/image-volume-smoke-test.sh "oci:$out/trixie" versions/pg18-trixie.env
PLATFORM=linux/arm64 ./scripts/image-volume-smoke-test.sh "oci-archive:/path/to/trixie.oci.tar" versions/pg18-trixie.env
```

## Automation

- **Pull requests** retain the required `Build and smoke test` check. It runs
  the target contract tests, both complete OCI qualifications and the published
  Bullseye regression on PostgreSQL 18.4.
- **Build and publish** selects only targets whose Docker directory or version
  file changed in a push to `main`. Shared script or workflow changes alone
  require a manual dispatch from `main` for one selected target. The workflow
  qualifies all its platforms before logging into GHCR. Skopeo copies the
  entire tested index to each generated tag with digest preservation and
  checks each registry digest. The job summary records exact references.
  Publication does not modify any downstream database configuration.
- **Check RUM package** runs daily, with independent jobs and PR branches for
  each target. Trixie requires matching candidates on both architectures before
  updating either checksum. Review SQL version changes explicitly. The watcher
  uses the release App's `FLUXZERO_BOT_CLIENT_ID` and `FLUXZERO_BOT_PRIVATE_KEY`
  Actions secrets so that its PRs trigger the required checks. Keep the
  installation and secret selection scoped to this repository.
- **MrPatch** tracks the two production Dockerfiles separately and excludes
  PostgreSQL major updates. Add a new target for another major or distribution.

To check the signed indexes locally, run the following commands. These update
the respective version files when PGDG metadata changes.

```bash
./scripts/check-rum-package.sh versions/pg18-trixie.env
./scripts/check-rum-package.sh versions/pg18-bullseye.env
```

## Archived Bullseye target

PGDG ended Bullseye updates on 31 August 2026 and moved its packages to the
[official archive](https://www.postgresql.org/message-id/apWm8-epjef2xpkM%40msg.df7cb.de).
`docker/pg18-bullseye/configure-pgdg.sh` makes both the build and package checker
use that archive, retaining APT signature verification and the package checksum.
RUM 1.3.15 remains the final available package for this target. A successful
archive check proves reproducibility. The packages no longer receive security updates.

## Consuming The Image

Consumer repositories should reference the published image from their
CloudNativePG extension configuration. This repository does not run
`CREATE EXTENSION rum` in production and does not manage Fluxzero Runtime
settings.

Example values for an existing Bullseye consumer follow. Select the matching
distribution and pin its released extension digest before adoption.

```yaml
flux:
  db:
    postgresqlExtensions:
      - name: rum
        image:
          reference: ghcr.io/fluxzero-io/postgresql-rum-cnpg-extension:1.3.15-pgdg11.2-pg18-bullseye
          pullPolicy: IfNotPresent
    database:
      extensions:
        - name: rum
          ensure: present
```

For Fluxzero Runtime search configuration, keep extension creation owned by the
CloudNativePG `Database` resource:

```yaml
flux:
  service:
    search:
      rum:
        enabled: true
        collections: "*"
        createExtension: false
        required: true
```

## References

- [CloudNativePG Image Volume Extensions](https://cloudnative-pg.io/docs/1.30/imagevolume_extensions/)
- [CloudNativePG extension image repository](https://github.com/cloudnative-pg/postgres-extensions-containers)
- [CloudNativePG extension catalogs](https://github.com/cloudnative-pg/artifacts/tree/main/image-catalogs-extensions)
- [RUM upstream source](https://github.com/postgrespro/rum)
- [PGDG apt repository](https://apt.postgresql.org/)
