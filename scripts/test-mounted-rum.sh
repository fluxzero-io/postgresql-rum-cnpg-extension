#!/bin/sh
# Runs inside the unmodified CNPG operand as postgres.
set -eu
. /etc/os-release
test "$VERSION_CODENAME" = "$EXPECTED_DISTRO"
test "$(dpkg --print-architecture)" = "$EXPECTED_ARCH"
export PATH="/usr/lib/postgresql/$PG_MAJOR/bin:$PATH"
deb="$(dpkg-query -W -f='${Version}' "postgresql-$PG_MAJOR")"
echo "$VERSION_CODENAME $EXPECTED_ARCH: $(postgres --version)"
test "${deb%%-*}" = "$EXPECTED_VERSION"
test "$(postgres --version)" = "postgres (PostgreSQL) $EXPECTED_VERSION (Debian $deb)"
if [ "$EXPECTED_DISTRO" = trixie ]; then
  dpkg --compare-versions "$deb" gt 18.7
fi

awk '$5 == "/extensions/rum" && $6 ~ /^ro(,|$)/ {found=1} END {exit !found}' /proc/self/mountinfo
test -s /extensions/rum/lib/rum.so
# Docker can mount the host variant of a multi-platform tag under emulation.
# Read ELF e_machine from the mounted file (both supported platforms are little-endian).
machine="$(od -An -t u2 -j 18 -N 2 /extensions/rum/lib/rum.so | tr -d ' ')"
case "$EXPECTED_ARCH:$machine" in
  amd64:62|arm64:183) sha256sum /extensions/rum/lib/rum.so ;;
  *) echo "Mounted rum.so ELF machine $machine does not match $EXPECTED_ARCH. Select the platform from an OCI layout or archive." >&2; exit 1 ;;
esac
grep -Fx "default_version = '$RUM_SQL_VERSION'" /extensions/rum/share/extension/rum.control
test ! -e "/usr/lib/postgresql/$PG_MAJOR/lib/rum.so"
test ! -e "/usr/share/postgresql/$PG_MAJOR/extension/rum.control"

export PGDATA=/tmp/rum-image-volume-data PGHOST=/tmp/rum-image-volume-run
mkdir -p "$PGDATA" "$PGHOST"
initdb -D "$PGDATA" --no-locale --encoding=UTF8
cat >> "$PGDATA/postgresql.conf" <<'CONFIG'
listen_addresses = ''
unix_socket_directories = '/tmp/rum-image-volume-run'
extension_control_path = '/extensions/rum/share:$system'
dynamic_library_path = '/extensions/rum/lib:$libdir'
CONFIG

sql() {
  psql -X -v ON_ERROR_STOP=1 -At -d postgres "$@"
}
check_search() {
  test "$(sql -c 'SHOW server_version')" = "$EXPECTED_VERSION (Debian $deb)"
  test "$(sql -c "SELECT extversion FROM pg_extension WHERE extname='rum'")" = "$RUM_SQL_VERSION"
  query="SELECT id FROM rum_smoke WHERE summary @@ to_tsquery('simple', 'needle') ORDER BY id"
  plan="$(sql -c "EXPLAIN (ANALYZE, COSTS OFF) $query")"
  echo "$plan"
  echo "$plan" | grep -Eq 'Index Scan (using |on )rum_smoke_summary_rum .*actual .*loops=[1-9]'
  hits="$(sql -c "SELECT array_agg(id) FROM ($query) AS matches")"
  echo "Expected $1, got $hits"
  test "$hits" = "$1"
}

pg_ctl -D "$PGDATA" -w start
sql <<'SQL'
SHOW extension_control_path;
SHOW dynamic_library_path;
CREATE EXTENSION rum;
SELECT extname, extversion FROM pg_extension WHERE extname = 'rum';
CREATE TABLE rum_smoke (id int PRIMARY KEY, summary tsvector);
INSERT INTO rum_smoke
SELECT id, to_tsvector('simple', CASE WHEN id IN (2,4,6) THEN 'needle' ELSE 'haystack' END)
FROM generate_series(1,10000) AS id;
CREATE INDEX rum_smoke_summary_rum ON rum_smoke USING rum (summary rum_tsvector_ops);
ANALYZE rum_smoke;
SQL
check_search '{2,4,6}'
sql <<'SQL'
UPDATE rum_smoke SET summary = 'haystack'::tsvector WHERE id = 2;
UPDATE rum_smoke SET summary = 'needle'::tsvector WHERE id = 3;
DELETE FROM rum_smoke WHERE id = 4;
INSERT INTO rum_smoke VALUES (10001, 'needle'::tsvector);
SQL
check_search '{3,6,10001}'
pg_ctl -D "$PGDATA" -m fast -w restart
check_search '{3,6,10001}'
pg_ctl -D "$PGDATA" -m fast -w stop
