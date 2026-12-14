#!/bin/sh
# A fixed read-only operation. Never evaluate client input as a shell command.
set -eu
if [ -n "${SSH_ORIGINAL_COMMAND:-}" ]; then
    echo 'Only the interactive settlement review is available.'
    exit 1
fi
printf '\nNovaBank   /   Settlement operations   /   Training data\n'
printf 'Access: read only     Account: nbops\n'
while true; do
    printf '\n[1] Review settlement     [2] End session\nChoice: '
    IFS= read -r choice || break
    case "$choice" in
        1) cat /srv/operations/settlement ;;
        2) echo 'Review closed.'; break ;;
        *) echo 'Choose 1 or 2.' ;;
    esac
done
