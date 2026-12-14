FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openssh-server openssh-client \
    && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* \
    && useradd --user-group --no-create-home --home-dir /srv/operations --shell /bin/sh --password '*' nbops \
    && install -d -m 755 /run/sshd /var/lib/novabank /srv/operations \
    && install -m 0440 -o root -g nbops /dev/null /srv/operations/settlement \
    && echo 'Synthetic batch NB-042 | 12 transfers | Reconciled' > /srv/operations/settlement
COPY sshd_config /etc/ssh/sshd_config
COPY --chmod=755 start.sh console.sh /usr/local/bin/
ENTRYPOINT ["/usr/local/bin/start.sh"]
