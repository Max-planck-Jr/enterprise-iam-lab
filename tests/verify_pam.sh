#!/usr/bin/env bash
# Run only on an ephemeral Linux Docker runner with no production JumpServer.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]] || { echo "Requires a disposable GitHub-hosted runner."; exit 1; }
[[ ! -e secrets/pam && -z $(docker network ls -q --filter name=novabank-pam_session) ]]
! docker inspect jms_koko >/dev/null 2>&1 || exit 1
compose=(docker compose -f compose.pam.yaml)
cleanup() {
    docker rm -f jms_koko >/dev/null 2>&1 || true
    "${compose[@]}" down -v
    rm -f secrets/pam/{operator,operator.pub,known_hosts}
}
trap cleanup EXIT
bash scripts/pam.sh target
# A stand-in tests attachment only. Real authorization and playback require JumpServer.
docker run -d --name jms_koko --entrypoint sleep "$("${compose[@]}" images -q ops01)" 300
bash scripts/pam.sh up
bash scripts/pam.sh status
[[ $(docker network inspect novabank-pam_session -f '{{.Internal}}') == true ]]
[[ -z $(docker port "$("${compose[@]}" ps -q ops01)") ]]
"${compose[@]}" exec -T ops01 sh -c 'echo "172.30.77.10 $(cat /var/lib/novabank/host_ed25519.pub)"' > secrets/pam/known_hosts
client=(ssh -F /dev/null -o UserKnownHostsFile=secrets/pam/known_hosts -o StrictHostKeyChecking=yes
        -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=5 -i secrets/pam/operator)
if "${client[@]}" root@172.30.77.10 </dev/null; then exit 1; fi
if "${client[@]}" nbops@172.30.77.10 date; then exit 1; fi
review() {
    local output
    output=$(printf 'invalid\n1\n2\n' | "${client[@]}" nbops@172.30.77.10)
    grep -q 'Choose 1 or 2' <<< "$output"
    grep -q 'Synthetic batch NB-042' <<< "$output"
    grep -q 'Review closed' <<< "$output"
}
review
bash scripts/pam.sh down
bash scripts/pam.sh up
review
echo 'Verified SSH menu, restricted account, internal network and persistent host key.'
