# RUM for CloudNativePG

CloudNativePG can mount [RUM](https://github.com/postgrespro/rum) alongside
the upstream PostgreSQL image using [Image Volume Extensions](https://cloudnative-pg.io/docs/1.30/imagevolume_extensions/).
This read-only OCI image contains `rum.so`, the control and SQL files, and
license information from the PostgreSQL Global Development Group (PGDG) package.

## Choose a compatible image

| Build target | Tested PostgreSQL image | Linux platforms | Extension image tag |
| --- | --- | --- | --- |
| [Trixie](versions/pg18-trixie.env) | `18.7-standard-trixie` | amd64, arm64 | `1.3.15-2.pgdg13.1-pg18-trixie` |
| [Bullseye](versions/pg18-bullseye.env) · legacy | `18.4` and `18.6` | amd64 | `1.3.15-pgdg11.2-pg18-bullseye` |

Check [Releases](https://github.com/fluxzero-io/postgresql-rum-cnpg-extension/releases)
for availability. For a released build, copy the full `image` value from
the attached `release.json`. It pins the extension by digest.

**PostgreSQL 18.6 cannot load the Trixie build above.** Match the exact
server image, distribution and architecture in the [compatibility matrix](COMPATIBILITY.md).
Bullseye remains available for existing installations. Its PGDG packages
no longer receive security updates.

## Mount and activate RUM

Check that the operator, Kubernetes nodes and container runtime support image
volumes. This `Cluster` example uses the existing **Bullseye amd64** image.
For Trixie, use the matching PostgreSQL image and replace the entire
`reference` with the one from the Trixie release.

```yaml
spec:
  postgresql:
    extensions:
      - name: rum
        image:
          reference: ghcr.io/fluxzero-io/postgresql-rum-cnpg-extension:1.3.15-pgdg11.2-pg18-bullseye@sha256:99bca3a0109dce809f4ecc413981adec10020510bff1f093558365796c151a56
```

Once the image is mounted, enable RUM in each database. If you manage a
CloudNativePG `Database` resource, add this entry to its `spec`.

```yaml
spec:
  extensions:
    - name: rum
      version: "1.3"
```

For a database managed through SQL, run `CREATE EXTENSION IF NOT EXISTS rum;`
with the appropriate privileges. Verify the installation in a fresh session.

```sql
SELECT extversion FROM pg_extension WHERE extname = 'rum';
CREATE TEMP TABLE documents (body tsvector);
INSERT INTO documents VALUES (to_tsvector('simple', 'search with RUM'));
CREATE INDEX documents_rum ON documents USING rum (body rum_tsvector_ops);
SELECT count(*) FROM documents WHERE body @@ to_tsquery('simple', 'rum');
```

Expect extension version `1.3` and one match. Before an upgrade, test both
images together on a copy of your data. Verify that existing indexes,
queries and restore procedures work.

## Project guides

- [Compatibility](COMPATIBILITY.md) explains the binary dependencies and qualification scope.
- [Contributing](CONTRIBUTING.md) covers local builds, tests and package updates.
- [Releasing](RELEASING.md) describes versioning, digest verification and recovery.
- [Security](SECURITY.md) explains how to report a vulnerability privately.

The packaging code is licensed under [Apache-2.0](LICENSE). The extension
image carries the PGDG package's own copyright and license information.
