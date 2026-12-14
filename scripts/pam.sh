#!/usr/bin/env bash
# Run in the dedicated Linux PAM VM only.
set -euo pipefail
cd "$(dirname "$0")/.."
compose=(docker compose -f compose.pam.yaml)
network=novabank-pam_session
key=secrets/pam/operator
installer=/opt/jumpserver-installer-v4.10.22
archive=jumpserver-installer-v4.10.22.tar.gz
digest=cbd3edd2847897d6916b6c4e9db18224fd53ca427541a6b38e13af873c2c4626

fail() { echo "$*" >&2; exit 1; }

prepare_key() {
    umask 077
    mkdir -p secrets/pam
    if [[ ! -e $key && ! -e $key.pub ]]; then
        ssh-keygen -q -t rsa -b 3072 -m PEM -N '' -C novabank-lab -f "$key"
    fi
    [[ -s $key && -s $key.pub ]] || fail 'Incomplete key pair. Restore it before proceeding.'
    chmod 600 "$key"
    chmod 644 "$key.pub"
    [[ $(ssh-keygen -y -P '' -f "$key" | cut -d' ' -f1,2) == "$(cut -d' ' -f1,2 "$key.pub")" ]] || fail 'Key mismatch.'
}

attached() {
    docker network inspect "$network" --format '{{range .Containers}}{{println .Name}}{{end}}' | grep -qx jms_koko
}

case "${1:-}" in
    download)
        tmp=$(mktemp -d)
        trap 'rm -rf "$tmp"' EXIT
        curl -fsSL "https://github.com/jumpserver/installer/releases/download/v4.10.22/$archive" -o "$tmp/$archive"
        (cd "$tmp" && echo "$digest  $archive" | sha256sum -c -)
        mkdir -p secrets/pam
        mv "$tmp/$archive" "secrets/pam/$archive"
        ;;
    install)
        [[ $EUID -eq 0 ]] || fail 'Use sudo for install on a dedicated clean VM.'
        [[ ! -e $installer && ! -e /opt/jumpserver ]] || fail 'Existing installation detected. Inspect /opt before continuing.'
        echo "$digest  secrets/pam/$archive" | sha256sum -c -
        tar -xzf "secrets/pam/$archive" -C /opt
        cd "$installer"
        ./jmsctl.sh install
        ./jmsctl.sh start
        ;;
    key) prepare_key ;;
    target|up)
        if [[ $1 == up ]]; then
            [[ $(docker inspect -f '{{.State.Running}}' jms_koko) == true ]] || fail 'Start JumpServer first.'
        fi
        prepare_key
        "${compose[@]}" up -d --wait --wait-timeout 90
        if [[ $1 == up ]]; then
            attached || docker network connect "$network" jms_koko
            attached || fail 'JumpServer is not connected to the training network.'
            echo 'JumpServer asset: ops01, SSH 172.30.77.10:22, username nbops'
        fi
        "${compose[@]}" exec -T ops01 ssh-keygen -lf /var/lib/novabank/host_ed25519.pub
        ;;
    status)
        "${compose[@]}" ps -a
        attached || fail 'Broker detached. Start JumpServer and run up.'
        echo 'jms_koko attached. Verify access and replay in the JumpServer UI.'
        ;;
    down)
        if attached; then docker network disconnect "$network" jms_koko; fi
        "${compose[@]}" down
        ;;
    *) echo 'Usage: bash scripts/pam.sh {download|install|key|target|up|status|down}' >&2; exit 2 ;;
esac
