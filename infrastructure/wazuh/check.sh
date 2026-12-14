#!/bin/bash
# Disposable manager image only. No dashboard, agents, indexer or published ports.
set -eu
# Restore the factory config normally populated by the image entrypoint.
bash /etc/cont-init.d/0-wazuh-init >/dev/null
cd /var/ossec
cp /lab/novabank_rules.xml etc/rules/
bin/wazuh-analysisd -t
bin/wazuh-db
bin/wazuh-analysisd
for attempt in {1..30}; do
    if [[ -S queue/sockets/logtest ]]; then break; fi
    sleep 1
done
while read -r event; do
    case "$event" in
        *'"denied"'*) rule=100512:7:json ;;
        *) rule=100511:3:json ;;
    esac
    echo "$event" | bin/wazuh-logtest -U "$rule"
    echo "Verified $rule"
done < /lab/events.jsonl
