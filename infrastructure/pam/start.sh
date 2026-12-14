#!/bin/sh
set -eu
install -m 0644 /run/novabank.pub /etc/ssh/novabank.pub
ssh-keygen -lf /etc/ssh/novabank.pub >/dev/null
key=/var/lib/novabank/host_ed25519
if [ ! -f "$key" ]; then
    ssh-keygen -q -t ed25519 -N '' -f "$key"
fi
/usr/sbin/sshd -t
exec /usr/sbin/sshd -D -e
