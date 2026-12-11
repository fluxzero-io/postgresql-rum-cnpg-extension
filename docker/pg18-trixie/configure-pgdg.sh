#!/bin/sh
set -eu
. /etc/os-release
test "$VERSION_CODENAME" = trixie

# Use only the active PGDG suite and the signing key from the pinned CNPG base.
cat > /etc/apt/sources.list.d/pgdg.sources <<'PGDG'
Types: deb
URIs: https://apt.postgresql.org/pub/repos/apt
Suites: trixie-pgdg
Components: main
Signed-By: /usr/share/postgresql-common/pgdg/apt.postgresql.org.gpg
PGDG
cat > /etc/apt/apt.conf.d/99rum <<'APT'
Dir::Etc::sourcelist "sources.list.d/pgdg.sources";
Dir::Etc::sourceparts "-";
APT::Update::Error-Mode "any";
APT
