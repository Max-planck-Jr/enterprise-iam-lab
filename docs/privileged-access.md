# Privileged access and monitoring

[Roadmap](roadmap.md) · [Client walkthrough](client-demo.md#show-a-controlled-session) · [Credential evidence](#4-test-credential-scope-and-monitoring) · [Recovery](#5-recover-an-interrupted-finance-change)

An operations reviewer needs to see one settlement result without receiving a server password or a general-purpose shell. Demonstrate denial, a short authorization window, a recorded review and denial after withdrawal. All records are synthetic.

| Exercise | Where it runs | Evidence |
| --- | --- | --- |
| JumpServer session | Existing Docker Desktop, on demand | Permission scope, closed session ID, operator and playback |
| OpenBao and Wazuh | Existing Docker host, Wazuh optional | Two allowed credential versions, one blocked write and matching Wazuh rules |
| AD recovery | Existing bridge workstation or CI | A fresh reconciliation after an uncertain write |

The exercises run independently. Start with [OpenBao alone](#4-test-credential-scope-and-monitoring) for the smallest rehearsal. Leave DC01, IIS01, midPoint and the workforce stack unchanged.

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

## 1. Start JumpServer only when needed

**No additional VMware VM is required.** Use Docker Desktop in Linux container mode on your existing Windows PC. This is a custom lab configuration based on the [upstream v4.10.22 components](https://github.com/jumpserver/installer/tree/v4.10.22/compose). For the vendor installer on a separate Linux host, follow the [optional VM rehearsal](pam-linux.md).

| To demonstrate | Run from the repository root in PowerShell | Resource use |
| --- | --- | --- |
| A credential change and denied write | `python scripts/pam_evidence.py` | One short-lived OpenBao container |
| A privileged browser session | `python scripts/pam_desktop.py up` | Six containers until stopped |
| Wazuh rule evaluation | `python scripts/pam_evidence.py --wazuh` | OpenBao then the Wazuh manager, one at a time |

Run one exercise at a time. Stop unused Windows VMs and pause unrelated lab services when convenient. An existing HTML report opens offline with no running containers. The first run downloads images and needs disk space. JumpServer's [standard installation](https://www.jumpserver.com/docs/v4/installation) recommends at least 4 CPU cores and 8 GB RAM. This lab omits components and shares the existing Docker engine. In a [Linux CI rehearsal](https://github.com/Max-planck-Jr/enterprise-iam-lab/actions/runs/49340416602), the six containers used about 1.75 GiB combined immediately after startup. This single idle sample excludes Docker Desktop, the Linux backend, image builds and session load. It does not establish a lower minimum.

1. Use a current Docker Desktop with Compose v2, Python 3.11+ and the Windows OpenSSH Client. Check `docker compose version`, `python --version` and `Get-Command ssh-keygen`. If needed, install **OpenSSH Client** under Windows Optional Features.
2. Keep the checkout in a private local folder. Check that port `8095` is free and the training subnet `172.30.77.0/24` does not overlap your VPN, VMware or Docker routes.
3. Start the stack and wait for the URL and host key fingerprint. Keep the fingerprint for the connection test.

```powershell
python scripts/pam_desktop.py up
```

Open [JumpServer on this PC](http://127.0.0.1:8095/). On a **fresh** installation use the [initial administrator login](https://www.jumpserver.com/docs/v4/installation) (`admin` / `ChangeMe`) and change the bootstrap password immediately. Keep the new password private. Subsequent runs use the saved account. Use the exact IP and port above.

The helper combines the [SSH target](../compose.pam.yaml) and [desktop overlay](../compose.pam.desktop.yaml) under project `novabank-pam-desktop`. The base file alone starts only the target. Core runs web and background tasks together with reduced worker settings. Web, Koko, PostgreSQL, Redis and ops01 complete the stack. RDP, database gateways, permanent monitoring services and a separate PAM guest are omitted.

Only the web port is published on loopback. Backend and SSH networks are internal. No container requests privileged mode or mounts the Docker socket. Use synthetic data on this trusted PC. Local HTTP and a shared Docker host are lab compromises. Anyone who controls Docker or the host can access the lab data.

The helper creates `secrets/pam/desktop.env` and a lab-only RSA key pair on first use. Protect these ignored files. Keep them together with the matching volumes for restarts. The unencrypted private key is only for the administrator to import. Keep it off screen and never send it to the reviewer. Do not copy secrets from the optional VM installation.

## 2. Authorize one reviewer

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
| Startup stalls or memory is tight | Check `python scripts/pam_desktop.py status` and Docker Desktop resource usage. Pause other workloads. Check port 8095 and the training subnet. Keep logs private. |
| No broker or connection timeout | Run `python scripts/pam_desktop.py up` and inspect `docker network inspect novabank-pam-desktop_session`. Both Koko and the target must appear. |
| Inventory or automated connectivity check fails | The target only accepts interactive menu sessions from the broker network. Test **Web CLI**. Automated shell commands and management tasks are deliberately unsupported. |
| Permission denied | Check rule validity, user, asset and account. Confirm the imported private key corresponds to the mounted public key. Avoid re-generating a mismatched pair. |
| No playback | Confirm the session ended, wait for processing and verify recording storage, disk space and reviewer permissions. Leave acceptance open until replay works. |

**Stop after the session.** The status command shows the project services. The down command removes the PAM containers and networks while preserving named volumes and local keys. It leaves the HR, midPoint and portal projects alone. Run `up` next time. The desktop services do not restart automatically with Docker.

```powershell
python scripts/pam_desktop.py status
python scripts/pam_desktop.py down
```

## 4. Test credential scope and monitoring

For the smallest run, stop JumpServer and run the first command. Add the second exercise only when you want to test the Wazuh rules. It starts another independent run. On Linux use `python3` with Docker access.

```powershell
python scripts/pam_evidence.py
```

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

**Acceptance boundary.** CI checks the Compose deployment on Linux, the restricted SSH menu, credential rules and simulated AD recovery. Verify operator sign-in, session playback and withdrawal interactively on your PC before presenting them as validated.

## Production design

**Deploy JumpServer separately in a protected management zone**, with its own hardened hosts or dedicated cluster, separate from employee workstations, HR, midPoint, application hosts and the systems it manages. The desktop Compose overlay is for synthetic exercises only. The optional VM walkthrough shows deployment separation but still uses lab settings.

```mermaid
flowchart TD
    Admin["Managed admin workstation"] -->|"TLS and MFA"| Gateway["Dedicated JumpServer gateway"]
    IGA["Approved, time-limited access"] -->|"Policy"| Gateway
    Vault["Managed credential vault"] -->|"Scoped credentials"| Gateway
    Gateway -->|"Allowlisted management ports"| Targets["Managed servers"]
    Gateway -->|"Session and decision events"| SIEM["Independent monitoring"]
    Gateway -->|"Protected recordings"| Archive["Restricted audit storage"]
    Auditor["Independent reviewer"] --> Archive
```

- Require named administrative identities, phishing-resistant MFA, trusted HTTPS and short approvals scoped to a target, account and protocol. Revoke expired authorizations and terminate sessions when required.
- Restrict management interfaces to approved gateways. Block routine direct access from user networks. Maintain separately controlled, monitored emergency access and test it.
- Store and rotate target credentials in a hardened vault. Avoid shared local keys. Separate administration, approvals and audit review.
- Forward security events to an independently managed SIEM. Encrypt and protect recordings from alteration. Define access, retention, privacy and deletion controls.
- Size for concurrent sessions, test failover and restores, patch supported releases and monitor availability. Never expose the local lab by changing its bind address.

These are target controls. The desktop lab has no live vault integration, corporate SSO or continuous event forwarding. See [Microsoft privileged access guidance](https://learn.microsoft.com/en-us/security/zero-trust/security-concept-privileged-access), [JumpServer authentication policies](https://www.jumpserver.com/docs/v4/security/auth-security) and [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/).
