# RUM compatibility

## Tested combinations

Each row describes a mounted extension and an upstream CloudNativePG operand.
Use [release records](https://github.com/fluxzero-io/postgresql-rum-cnpg-extension/releases)
for exact published image references. The platform-specific checksum pins
are in the target files.

| Extension | PostgreSQL operand | Platform | Result |
| --- | --- | --- | --- |
| [Trixie](versions/pg18-trixie.env) · `1.3.15-2.pgdg13+1` | [18.7-standard-trixie](docker/pg18-trixie/Dockerfile) | linux/amd64, linux/arm64 | Build and mount tests pass |
| Same Trixie package | 18.6 on Trixie or Bullseye | linux/amd64 | Fails to load `rum.so` |
| [Published Bullseye](versions/bullseye-release.env) · `1.3.15-1.pgdg11+2` | 18.4 and 18.6 on Bullseye | linux/amd64 | Legacy regression tests pass |

The [Bullseye build](docker/pg18-bullseye/Dockerfile) still uses 18.6. Its
rebuild and the two checks against the historical GHCR digest are separate.
PGDG [archived Bullseye](https://www.postgresql.org/message-id/apWm8-epjef2xpkM%40msg.df7cb.de)
after 31 August 2026. A successful check of the signed archive confirms
availability of the frozen package. Security updates have ended.

## Why the operating system matters

The final image starts `FROM scratch`. At runtime PostgreSQL loads native
code from `/extensions/rum/lib/rum.so`. The processor architecture, server
symbols and shared libraries in the operand must match that code. Debian
also determines which PGDG package is installed. Qualify new combinations
before use, even within a PostgreSQL major version.

For example, loading the Trixie package above in PostgreSQL 18.6 fails with
`undefined symbol: DatumGetHeapTupleHeader`. Compare the PostgreSQL headers
for [18.6](https://github.com/postgres/postgres/blob/REL_18_6/src/include/fmgr.h#L295)
and [18.7](https://github.com/postgres/postgres/blob/REL_18_7/src/include/fmgr.h#L299).
The package requires `postgresql-18 (>> 18.7)`. The full Debian version
`18.7-1.pgdg13+5` satisfies the dependency. The Trixie build checks the
installed package and server binary before and after installing RUM with
`dpkg`. An implicit PostgreSQL upgrade fails the build.

## Which version to use

| Value | Meaning |
| --- | --- |
| `1.3.15` | Upstream RUM release for both targets |
| `1.3.15-2.pgdg13+1` | Exact PGDG package revision for Trixie, with a different SHA-256 per architecture |
| `1.3` | SQL extension version from `rum.control` and `pg_extension.extversion` |
| Operand index digest | Identifies the PostgreSQL server image |
| Extension index digest | Identifies the complete RUM artifact to mount |
| Platform manifest digest | Identifies the specific image selected from that index |

## What qualification proves

The test starts the upstream server with RUM mounted read-only and no
preinstalled copy. It verifies the operating system, server and Debian
versions, package labels, CPU architecture and mounted ELF library. It sets
the same search paths as the image volume integration.

```text
extension_control_path = '/extensions/rum/share:$system'
dynamic_library_path = '/extensions/rum/lib:$libdir'
```

The SQL test creates RUM, indexes 10,000 rows using `rum_tsvector_ops` and
requires an executed RUM scan in `EXPLAIN ANALYZE`. It checks matching IDs
before writes, after two updates, one deletion and one insertion, and again
after a server restart. The test uses a new data directory. Existing data,
physical upgrades, backup recovery, operator reconciliation and cluster
rollouts require separate checks in the consuming environment.
