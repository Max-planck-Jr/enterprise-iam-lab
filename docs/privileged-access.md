# Privileged access and monitoring

[Roadmap](roadmap.md) · [Client walkthrough](client-demo.md#show-a-controlled-session) · [Credential evidence](#4-test-credential-scope-and-monitoring) · [Recovery](#5-recover-an-interrupted-finance-change)

An operations reviewer needs to see one settlement result without receiving a server password or a general-purpose shell. Demonstrate denial, a short authorization window, a recorded review and denial after withdrawal. All records are synthetic.

| Exercise | Where it runs | Evidence |
| --- | --- | --- |
| JumpServer session | One dedicated Ubuntu Desktop VM | Permission scope, closed session ID, operator and playback |
| OpenBao and Wazuh | Existing Linux-container Docker host or PAM VM | Two allowed credential versions, one blocked write and matching Wazuh rules |
| AD recovery | Existing bridge workstation or CI | A fresh reconciliation after an uncertain write |

The exercises run independently. You can start with [OpenBao and Wazuh](#4-test-credential-scope-and-monitoring) on Windows while preparing the VM. Leave DC01, IIS01, midPoint and the workforce stack unchanged.

```mermaid
flowchart TD
    Admin["JumpServer administrator"] -->|"Time-limited permission"| Rule{"May this operator connect?"}
    User["Operations reviewer"] -->|"Web Terminal"| Rule
    Rule -->|No| Deny["No access to ops01"]
    Rule -->|Yes| Koko["JumpServer SSH broker"]
    Koko -->|"Managed key · nbops"| Asset["Read-only settlement menu"]
    Koko -->|"Session recording"| Audit["JumpServer audit history"]
    Auditor["Reviewer of evidence"] -->|"Verify actor, time and replay"| Audit
```

## 1. Prepare the PAM VM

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

## 2. Connect the training asset

From the repository root in the VM, with internet still available for the initial build, run:

```bash
sudo bash scripts/pam.sh up
sudo bash scripts/pam.sh status
```

Expect a healthy `ops01`, the SSH host key fingerprint and `jms_koko attached`. Record the fingerprint privately. Disconnect the VMware NAT adapter after setup. Docker networking and the guest's loopback address remain available.

The [Compose project](../compose.pam.yaml) publishes no SSH port. It attaches JumpServer's Koko container to a dedicated internal network. Only the public key is mounted into the target. The target's host key survives normal restarts. The Docker host is a trusted administrative boundary. Keep operators out of its OS account, Docker and the installer directory.

Follow the [JumpServer v4 quickstart](https://www.jumpserver.com/docs/v4/quickstart) with these narrower permissions. Menu labels may vary by build.

1. **Console → Users** — create a local user `ops.reviewer` with a unique lab email, local password and ordinary user roles. Use manual password setup if email is unavailable. Use a separate browser profile to complete first sign-in. Never assign administrator rights to the operator.
2. **Console → Assets → Hosts → Create → Linux** — enter name `ops01`, IP `172.30.77.10`, SSH port `22` and the default node. Under **Accounts → Add**, set both name and username to `nbops`. Select SSH private key and import `secrets/pam/operator` using the setup browser. The `.pub` file is already on the target. Leave passphrase empty for this disposable key. Save the account and asset.
3. **Before granting** — open Web Terminal as `ops.reviewer`. Verify that `ops01` is unavailable. If it is visible, check inherited user-group and node permissions first.
4. **Console → Authorization → Create** — name the rule `NB-Settlement-Review`. Select only `ops.reviewer`, only asset `ops01`, only account `nbops` and SSH only. Permit connection, exclude file transfer and clipboard actions where offered. Set a short explicit expiry, for example 15 minutes from now. Check the displayed time zone. Save and inspect the resulting scope. Keep the asset dedicated to this one account.

> [!IMPORTANT]
> The privilege is access to the protected settlement result. The target's [forced menu](../infrastructure/pam/console.sh) rejects supplied commands, restricts input to two choices and offers no administrative shell. Root and password SSH logins are disabled. The JumpServer user is local. No midPoint role or AD group automatically grants this session.

## 3. Verify access, playback and withdrawal

1. As the operator, refresh Web Terminal and select **ops01 → SSH → nbops → Web CLI → Connect**. Compare the host fingerprint if prompted. Stop on an unexplained mismatch.
2. Select **1** to review `Synthetic batch NB-042 | 12 transfers | Reconciled`. Select **2** to end the session. The operator never types the target key or a server password.
3. In the privileged audit view open **Audits → Asset sessions → Historical sessions**. Find the closed session and verify its user, asset, target account, SSH protocol and timestamps. Use **Playback** to confirm the displayed batch. A session listing alone is insufficient proof of playback. Menu input may not produce shell command records.
4. Disable the authorization or let it expire. Check for any active sessions and explicitly terminate remaining ones before testing a **new** connection. Confirm the operator cannot reopen the asset. Removing a permission alone does not demonstrate termination of an existing session.
5. Record the rule name, expiry, closed session ID, playback result and fresh denial in your protected rehearsal notes. Avoid committing recordings, raw logs or secrets. Keep recording access limited to authorized reviewers.

| Symptom | Check |
| --- | --- |
| Installer interrupted | Inspect `sudo docker ps -a` and the installer directory. The helper stops on an existing installation. Preserve its config and data. |
| No broker or connection timeout | Start JumpServer, rerun `sudo bash scripts/pam.sh up` after broker recreation and inspect `sudo docker network inspect novabank-pam_session`. Both Koko and the target must appear. |
| Inventory or automated connectivity check fails | The target only accepts interactive menu sessions from the broker network. Test **Web CLI**. Automated shell commands and management tasks are deliberately unsupported. |
| Permission denied | Check rule validity, user, asset and account. Confirm the imported private key corresponds to the mounted public key. Avoid re-generating a mismatched pair. |
| No playback | Confirm the session ended, wait for processing and verify recording storage, disk space and reviewer permissions. Leave acceptance open until replay works. |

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

## 4. Test credential scope and monitoring

Run on the physical PC with Docker Desktop in Linux container mode and Python 3.11+ from the repository root. This command works independently of JumpServer. The first run downloads two images. On Linux use `python3` with Docker access.

```powershell
python scripts/pam_evidence.py --wazuh
```

The [exercise](../scripts/pam_evidence.py) starts an in-memory OpenBao development server in a network-isolated container, enables file auditing and gives a two-minute token create/update permissions for exactly `training/data/ops01`. It creates and replaces a synthetic credential and checks a write outside that scope is refused. It never uses the JumpServer SSH key.

| Expected event | Result | Wazuh test |
| --- | --- | --- |
| Create a credential at the authorized path | Version 1 | `100511` level 3 |
| Replace that credential | Version 2 | `100511` level 3 |
| Attempt to write `training/data/outside` | Denied | `100512` level 7 |

The script validates matching request and response IDs and writes only selected metadata to a new `secrets/pam/<request-id>.jsonl`. Open the matching HTML report printed at completion in a browser. Expand **Audit reference** for timestamps and request IDs. Keep the metadata private. The [training rules](../infrastructure/wazuh/novabank_rules.xml) run through `wazuh-logtest` in a disposable manager. Verify all three matches. A JSONL file alone confirms only the OpenBao portion. Omit `--wazuh` for an OpenBao-only check.

This is a repeatable policy test. Every run starts fresh. Neither a persistent vault nor a live Wazuh collector is installed. No session recording is forwarded. See [OpenBao audit configuration](https://openbao.org/docs/configuration/audit/) and [Wazuh rule testing](https://documentation.wazuh.com/current/user-manual/reference/tools/wazuh-logtest.html).

## 5. Recover an interrupted Finance change

If the [AD bridge](ad-finance.md#6-demonstrate-grant-and-revocation) stops before confirmation, mark the result unknown. Check the current midPoint decision and actual AD membership. Run a fresh preview for the same employee. Only apply a remaining change that matches the current authorization, then verify the group again. Never replay a stale grant after revocation.

```powershell
python -m pip install -r requirements-ad.txt
python tests/verify_ad_finance.py
```

The in-memory tests simulate loss of confirmation after both add and removal, plus an interrupted grant followed by revocation. They verify that retries avoid duplicate writes and respect the changed decision. These tests leave your live directory untouched.

**Acceptance boundary.** CI verifies the SSH target using a stand-in network peer and exercises recovery with a simulated directory. Confirm the real JumpServer session, recording and withdrawal on your own VM before presenting them as verified.
