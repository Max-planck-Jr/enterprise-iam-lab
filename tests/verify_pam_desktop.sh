#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose -p novabank-pam-desktop --env-file secrets/pam/desktop.env -f compose.pam.yaml -f compose.pam.desktop.yaml)
diagnose() {
    "${compose[@]}" ps -a
    "${compose[@]}" logs --tail 40 | grep -Ei 'error|failed|not found|permission denied|exception|unknown|invalid|critical' | grep -Eiv 'key|token|password|secret|authorization' || true
}
trap diagnose ERR
python3 scripts/pam_desktop.py up
python3 scripts/pam_desktop.py status
curl -fsS http://127.0.0.1:8095/api/health/ >/dev/null
curl -fsS http://127.0.0.1:8095/koko/health/ >/dev/null
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'
python3 scripts/pam_desktop.py down
