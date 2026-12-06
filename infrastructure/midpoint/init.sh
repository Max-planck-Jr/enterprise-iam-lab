#!/usr/bin/env bash
set -euo pipefail

cd /opt/midpoint
bin/midpoint.sh init-native

temporary_dir=$(mktemp -d)
trap 'rm -rf "$temporary_dir"' EXIT
probe="$temporary_dir/schema.sql"
cat > "$probe" <<'SQL'
SELECT
    CASE WHEN to_regclass('midpoint.m_object') IS NULL
         THEN 'repository_missing' ELSE 'repository_ready' END,
    CASE WHEN to_regclass('midpoint.ma_audit_event') IS NULL
         THEN 'audit_missing' ELSE 'audit_ready' END;
SQL

check_schema() {
    bin/ninja.sh -B run-sql --mode REPOSITORY --scripts "$probe" --result
}

schema=$(check_schema)
case "$schema" in
    *repository_missing*) bin/ninja.sh -B run-sql --create --mode REPOSITORY ;;
    *repository_ready*) ;;
    *) echo "Could not determine midPoint repository schema state." >&2; exit 1 ;;
esac
case "$schema" in
    *audit_missing*) bin/ninja.sh -B run-sql --create --mode AUDIT ;;
    *audit_ready*) ;;
    *) echo "Could not determine midPoint audit schema state." >&2; exit 1 ;;
esac

if ! check_schema | grep -Fx 'repository_ready|audit_ready'; then
    echo "midPoint repository or audit schema is still missing." >&2
    exit 1
fi
