# syntax=docker/dockerfile:1@sha256:4edf897a3ffa55b89f906fc8cc78afdb3f1834cc9c7083565e611a8a7d5fe99e

FROM ghcr.io/cloudnative-pg/postgresql:18.7-standard-trixie@sha256:1c9eaa2c2ac01df8deb789cd992f50d5814fa5b47e97e9ee83849638bd62c93f AS build
ARG TARGETARCH
ARG PG_MAJOR
ARG PG_VERSION
ARG RUM_PACKAGE
ARG RUM_PACKAGE_VERSION
ARG RUM_PACKAGE_SHA256
ARG RUM_UPSTREAM_VERSION
ARG RUM_SQL_VERSION

USER root
COPY configure-pgdg.sh /tmp/configure-pgdg.sh
RUN <<'INSTALL'
set -eux
test "$PG_MAJOR" = 18
test "$RUM_PACKAGE" = "postgresql-$PG_MAJOR-rum"
test "${RUM_PACKAGE_VERSION%%-*}" = "$RUM_UPSTREAM_VERSION"
test "$(dpkg --print-architecture)" = "$TARGETARCH"
sh /tmp/configure-pgdg.sh
apt-get update
cd /tmp
apt-get download "$RUM_PACKAGE=$RUM_PACKAGE_VERSION"
set -- "${RUM_PACKAGE}_"*.deb
test "$#" -eq 1
echo "$RUM_PACKAGE_SHA256  $1" | sha256sum -c -
test "$(dpkg-deb -f "$1" Package)" = "$RUM_PACKAGE"
test "$(dpkg-deb -f "$1" Version)" = "$RUM_PACKAGE_VERSION"
test "$(dpkg-deb -f "$1" Architecture)" = "$TARGETARCH"

# Compare the full Debian version. Its revision satisfies the strict dependency.
pg_deb="$(dpkg-query -W -f='${Version}' "postgresql-$PG_MAJOR")"
postgres="/usr/lib/postgresql/$PG_MAJOR/bin/postgres"
server="$("$postgres" --version)"
dpkg --compare-versions "$pg_deb" gt 18.7
test "${pg_deb%%-*}" = "$PG_VERSION"
test "$server" = "postgres (PostgreSQL) $PG_VERSION (Debian $pg_deb)"
DEBIAN_FRONTEND=noninteractive dpkg -i "$1"
test "$(dpkg-query -W -f='${Version}' "postgresql-$PG_MAJOR")" = "$pg_deb"
test "$("$postgres" --version)" = "$server"
test "$(dpkg-query -W -f='${Version}' "$RUM_PACKAGE")" = "$RUM_PACKAGE_VERSION"

ext="/usr/share/postgresql/$PG_MAJOR/extension"
grep -Fx "default_version = '$RUM_SQL_VERSION'" "$ext/rum.control"
mkdir -p /rum/share/extension /rum/lib /rum/licenses
cp "$ext/rum.control" "$ext"/rum--*.sql /rum/share/extension/
cp "/usr/lib/postgresql/$PG_MAJOR/lib/rum.so" /rum/lib/
cp "/usr/share/doc/$RUM_PACKAGE/copyright" /rum/licenses/
INSTALL

FROM scratch
ARG PG_MAJOR
ARG PG_VERSION
ARG PG_DISTRO
ARG RUM_PACKAGE_VERSION
ARG RUM_PACKAGE_SHA256
ARG RUM_UPSTREAM_VERSION
ARG RUM_SQL_VERSION

LABEL org.opencontainers.image.title="PostgreSQL RUM extension for CloudNativePG"
LABEL org.opencontainers.image.description="Extension-only image containing RUM files for CloudNativePG Image Volume Extensions"
LABEL org.opencontainers.image.source="https://github.com/fluxzero-io/postgresql-rum-cnpg-extension"
LABEL io.cloudnativepg.image.base.pgmajor="${PG_MAJOR}"
LABEL io.cloudnativepg.image.base.version="${PG_VERSION}"
LABEL io.cloudnativepg.image.base.os="${PG_DISTRO}"
LABEL io.cloudnativepg.image.sql.version="${RUM_PACKAGE_VERSION}"
LABEL io.cloudnativepg.image.sql.package_sha256="${RUM_PACKAGE_SHA256}"
LABEL io.fluxzero.rum.upstream-version="${RUM_UPSTREAM_VERSION}"
LABEL io.fluxzero.rum.extension-version="${RUM_SQL_VERSION}"

COPY --from=build /rum/ /
