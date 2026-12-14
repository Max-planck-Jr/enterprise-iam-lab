#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose -p novabank-pam-desktop --env-file secrets/pam/desktop.env -f compose.pam.yaml -f compose.pam.desktop.yaml)
diagnose() {
    "${compose[@]}" ps -a
    "${compose[@]}" logs --tail 20 koko web | grep -Eiv 'key|token|password|secret|authorization' || true
    "${compose[@]}" logs --tail 20 koko | grep -q "Parse Terminal private key failed" && echo "Missing or malformed terminal host key" || true
    "${compose[@]}" logs --tail 40 | grep -Ei 'error|failed|not found|permission denied|exception|unknown|invalid|critical' | grep -Eiv 'key|token|password|secret|authorization' || true
}
trap diagnose ERR
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]] || exit 1
PYTHONPATH=scripts python3 -c 'import pam_desktop as p; p.initialize()'
while IFS="=" read -r name value; do echo "::add-mask::$value"; done < secrets/pam/desktop.env
python3 scripts/pam_desktop.py up
python3 scripts/pam_desktop.py status
curl -fsS http://127.0.0.1:8095/api/health/ >/dev/null
curl -fsS http://127.0.0.1:8095/koko/health/ >/dev/null
docker run --rm --network "container:$("${compose[@]}" ps -q koko)" --entrypoint ssh-keyscan "$("${compose[@]}" images -q ops01)" -T 5 -t ed25519 172.30.77.10 >/dev/null
curl -fsSL http://127.0.0.1:8095/core/auth/login/ >/dev/null
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'

# Persisted state must outlive down. Use the same keys on the second boot.
sha256sum secrets/pam/{desktop.env,operator,operator.pub} > "$RUNNER_TEMP/pam-checksums"
fingerprint=$("${compose[@]}" exec -T ops01 ssh-keygen -lf /var/lib/novabank/host_ed25519.pub)
db_id=$("${compose[@]}" exec -T postgresql psql -U postgres -d jumpserver -Atc 'SELECT system_identifier FROM pg_control_system()')
python3 scripts/pam_desktop.py down
python3 scripts/pam_desktop.py up
sha256sum --check "$RUNNER_TEMP/pam-checksums"
[[ $fingerprint == "$("${compose[@]}" exec -T ops01 ssh-keygen -lf /var/lib/novabank/host_ed25519.pub)" ]]
[[ -n $db_id && $db_id == "$("${compose[@]}" exec -T postgresql psql -U postgres -d jumpserver -Atc 'SELECT system_identifier FROM pg_control_system()')" ]]
curl -fsS http://127.0.0.1:8095/koko/health/ >/dev/null
python3 scripts/pam_desktop.py down
