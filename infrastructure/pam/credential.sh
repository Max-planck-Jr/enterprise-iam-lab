#!/bin/sh
# Invoked only inside the disposable OpenBao container, with no external network.
set -eu
umask 077
work=$(mktemp -d)
export BAO_ADDR=http://127.0.0.1:8200
export BAO_DEV_ROOT_TOKEN_ID="$(cat /proc/sys/kernel/random/uuid)"
export BAO_TOKEN="$BAO_DEV_ROOT_TOKEN_ID"
cat >"$work/audit.hcl" <<CONFIG
audit "file" "session" {
  options {
    file_path = "$work/events"
  }
}
CONFIG
bao server -config="$work/audit.hcl" -dev-no-store-token -dev -dev-listen-address=127.0.0.1:8200 >"$work/server" 2>&1 &
server=$!
cleanup() {
    kill "$server" 2>/dev/null || true
    wait "$server" || true
    rm -rf "$work"
}
trap cleanup EXIT
tries=0
until bao status >/dev/null 2>&1; do
    tries=$((tries+1))
    [ "$tries" -lt 30 ] || { echo "OpenBao unavailable" >&2; exit 1; }
    sleep 1
done
bao secrets enable -path=training -version=2 kv >/dev/null
bao policy write settlement-writer - >/dev/null <<'POLICY'
path "training/data/ops01" {
  capabilities = ["create", "update"]
}
POLICY
writer=$(bao token create -policy=settlement-writer -no-default-policy -ttl=2m -field=token)
write_version() {
    printf '{"data":{"credential":"%s"}}' "$(cat /proc/sys/kernel/random/uuid)" |
        BAO_TOKEN="$writer" bao write "training/data/$1" - >/dev/null
}
write_version ops01
write_version ops01
if write_version outside 2>"$work/denied"; then
    echo "Unexpected grant outside the scoped path" >&2
    exit 1
fi
grep -q '403' "$work/denied"
[ "$(bao read -field=current_version training/metadata/ops01)" = 2 ]
cat "$work/events"
