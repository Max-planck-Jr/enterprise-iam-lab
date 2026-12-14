# Optional isolated Linux rehearsal

[Default Docker Desktop setup](privileged-access.md) · [Production architecture](privileged-access.md#production-design)

Choose this alternative only to rehearse the upstream installer on a separate machine. It uses additional resources and the installer may configure privileged containers. Use independent keys and data. A dedicated VM alone does not provide production hardening.

## Prepare the PAM VM

**Use one disposable Linux VM** to keep the vendor installer, privileged containers and session recordings away from the Windows domain. The SSH target is a container inside this VM. No additional target VM or AD account is needed.

1. Download [Ubuntu Desktop 24.04 LTS for AMD64](https://releases.ubuntu.com/24.04/). In VMware Workstation choose **Create a New Virtual Machine → Typical**, select the ISO, name it `pam01` and use 4 virtual CPUs, at least 8 GB RAM and a 60 GB virtual disk. These are lab sizing choices. Allocate more memory if running the monitoring exercise concurrently.
2. Use **NAT** for installation and image downloads, without port forwarding. Keep the VM off bridged and shared lab networks. The installer publishes services on the guest. Use a private, trusted setup environment and disconnect the virtual NIC for the demonstration. Run the browser **inside the VM**. Local HTTP is only for this isolated rehearsal. Use [JumpServer's installation and HTTPS guidance](https://www.jumpserver.com/docs/v4/installation) before any remote access.
3. Install Ubuntu, create a local setup user, restart and open Terminal. Check `ip route` for conflicts with the JumpServer default `192.168.250.0/24` and the training network `172.30.77.0/24`. Resolve overlaps before proceeding.

```bash
sudo apt update
sudo apt install -y git curl wget ca-certificates tar iptables gettext openssh-client python3
git clone https://github.com/Max-planck-Jr/enterprise-iam-lab.git
cd enterprise-iam-lab
bash scripts/pam.sh download
bash scripts/pam.sh key
```

The [helper](../scripts/pam.sh) downloads the [v4.10.22 installer](https://github.com/jumpserver/installer/releases/tag/v4.10.22) and checks its SHA-256. It generates an unencrypted, lab-only RSA key pair under ignored `secrets/pam/`. Run **key as the setup user**, so that user can import the private file through the local browser. Restrict access to this VM and directory. Never share the key with the operator or display it in a demo.

Review the installer before running it as root. It installs or configures Docker and Compose, downloads images, creates persistent storage and prints sensitive bootstrap settings. Keep the terminal private. Use a clean VM, take a clean snapshot first and avoid real credentials.

```bash
sudo bash scripts/pam.sh install
```

Choose the Community Edition defaults, bundled local database and Redis, default ports, English (`en`) and your time zone, for example `Europe/Brussels`. Keep the Koko broker enabled. Leave any optional vault integration disabled. The credential exercise uses an independent disposable instance.

Open [JumpServer on this VM](http://127.0.0.1/) in the guest browser. Use the bootstrap sign-in shown by the installer and immediately set a unique administrator password. Confirm the console opens. If browser origin checks fail, configure the exact trusted host and port in `DOMAINS` in `/opt/jumpserver/config/config.txt` and restart the installer stack. Avoid wildcard origins.

## Connect the training asset

From the repository root in the VM, with internet still available for the initial build, run:

```bash
sudo bash scripts/pam.sh up
sudo bash scripts/pam.sh status
```

Expect a healthy `ops01`, the SSH host key fingerprint and `jms_koko attached`. Record the fingerprint privately. Disconnect the VMware NAT adapter after setup. Docker networking and the guest's loopback address remain available.

The [Compose project](../compose.pam.yaml) publishes no SSH port. It attaches JumpServer's Koko container to a dedicated internal network. Only the public key is mounted into the target. The target's host key survives normal restarts. The Docker host is a trusted administrative boundary. Keep operators out of its OS account, Docker and the installer directory.

Continue with [JumpServer authorization](privileged-access.md#2-authorize-one-reviewer), keeping the browser inside the VM. For a detached broker, rerun `sudo bash scripts/pam.sh up` and inspect `sudo docker network inspect novabank-pam_session`.

**Pause and resume** from the VM repository root. Stop the target before taking down the broker. These commands preserve the key material and named volume.

```bash
sudo bash scripts/pam.sh down
sudo /opt/jumpserver-installer-v4.10.22/jmsctl.sh down
```

```bash
sudo /opt/jumpserver-installer-v4.10.22/jmsctl.sh start
sudo bash scripts/pam.sh up
```

For final retirement, remove the authorization and asset account, archive only approved evidence and retire the disposable VM and its snapshots according to lab policy. Stopping containers alone leaves stored keys and recordings on disk.
