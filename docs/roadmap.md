# Implementation roadmap

[Project overview](../README.md) · [Architecture](architecture.md) · [Workforce lifecycle](workforce-lifecycle.md)

| Phase | Deliverable | Acceptance criteria |
| --- | --- | --- |
| 1. Foundation | Git repository, architecture, lifecycle diagrams, local setup checks | Markdown links resolve, Mermaid source is reviewable, and local host and remote readiness are recorded |
| 2. HR and governance foundation | [Local OrangeHRM and midPoint deployment](local-installation.md) with separate databases, then a synthetic HR identity import | Both services start and retain data after restart. A test employee imports once, correlates on a stable employee ID, and imports again without creating a duplicate. |
| 3. First governed lifecycle | [midPoint joiner policy](joiner-policy.md), [scheduled HR sync](hr-sync.md), [Okta account staging and group assignment](okta-provisioning.md), [employee portal](employee-portal.md), and [leaver revocation](leaver.md) | An eligible joiner gets the portal. Finance Reporting is denied before approval and available after it. A leaver loses managed access with evidence of the target outcome. |
| 4. Directory and app expansion | [Active Directory and IIS](ad-finance.md), downstream SSO and provisioning, [Finance mover](mover.md), [Finance access certification](finance-access-review.md), [Okta reconciliation](okta-reconciliation.md), and [Finance segregation of duties](finance-sod.md) | An approved mover receives the new role after conflicting access is removed. Reconciliation detects drift. A completed certification records an owner decision and verifies resulting removals. |
| 5. Privileged access and monitoring | [JumpServer, OpenBao, Wazuh and recovery exercises](privileged-access.md) | A controlled session produces audit evidence. A scoped credential action is traceable. An interrupted provisioning run recovers without duplicate or unintended grants. |
| 6. Non-human identities | [AI agent discovery, shadow AI and access review](ai-discovery.md) with optional delegation where supported | A supported identity is discovered, assigned an owner, assessed, remediated, and reassessed. A delegated agent demo requires tenant validation of XAA and the relevant discovery sources. |
| 7. Microsoft Entra ID | Connect the Entra ID demo tenant and reconcile governed access | Verify target identity correlation and the planned access lifecycle outcomes in Entra ID. |

## Phase 6 progress

The [local runtime](ai-agents.md) executes Finance, HR and Shadow assistants. It demonstrates role checks, scoped local delegation, revocation and shadow containment. A presenter can export the inventory for comparison in the Phase 6 report. [Okta and ISPM integration](okta-ispm.md) supports staging approved registrations, verifying current status before tool reads and receiving redacted issue summaries. Live tenant acceptance requires separate evidence of a verified agent ID and an actual ISPM delivery.

The [AI review](ai-discovery.md) supports an offline client rehearsal, normalized ISPM observations, CrowdStrike Falcon endpoint and MCP records from ISPM and an optional read-only Okta registration check. Confirm the installed sources and validate ownership, remediation and recheck in the tenant before claiming live coverage. Cross App Access remains a separate validation step.

## Phase 5 progress

[Privileged access and monitoring](privileged-access.md) adds an isolated SSH training asset for JumpServer, a short-lived OpenBao policy exercise, offline Wazuh rule checks and interrupted AD write tests. Use the on-demand Docker Desktop project to verify the JumpServer grant, playback and withdrawal. A dedicated VM is optional for rehearsal. [Production requires separate management infrastructure](privileged-access.md#production-design). Persistent credential management, live log forwarding and AD integration with the bastion remain future work.

## Phase 4 progress

The [Finance mover](mover.md) removes Finance Reporting and verifies baseline retention in Okta. The [Finance segregation-of-duties milestone](finance-sod.md) adds a native midPoint control and a browser walkthrough for a blocked grant and an approved replacement after removal. Payment Release is currently a midPoint role. The [Okta reconciliation report](okta-reconciliation.md) compares Finance and Workforce Baseline membership against the effective midPoint roles. The [Finance access review](finance-access-review.md) records owner decisions in midPoint and documents manual Okta removal with independent reconciliation. The [AD and IIS milestone](ad-finance.md) adds an on-premises Finance page backed by a dedicated AD group and a scoped LDAPS reconciliation command for staged users. A Windows lab run remains to verify the complete path.

## First governed lifecycle

The local lab supports [HR intake and profile updates](hr-sync.md) and [Finance requests driven by the OrangeHRM subunit](joiner-policy.md#request-finance-reporting-from-the-orangehrm-subunit). The operator activates the identity and applies the workforce baseline. The separate Finance command submits an approval case when invoked, and the role owner approves or rejects it in midPoint. The Okta demo stages the account and assigns governed groups. The employee portal uses Okta sign-in to enforce the baseline and Finance grants. The [leaver command](leaver.md) verifies the effective HR termination, then disables the midPoint identity and revokes managed Okta access.

## Phase 1 readiness

- **Local workstation.** Check Docker Engine and Compose with `docker version` and `docker compose version`. The client and Docker server must both respond before the container deployment is verified.
- **Windows integration host.** Verify [both Windows VMs and the physical bridge PC](ad-troubleshooting.md) share the intended lab network. Record a denial, a verified grant and a verified revocation with fresh employee sign-ins.
- **Network.** Keep internal databases on a Compose network. Start with host-only service bindings and introduce VM or cloud reachability only for the flows that require it.
- **Source control.** Commit synthetic fixtures and placeholder configuration. Keep environment files, private keys, and local credentials out of Git.
- **Cloud tenants.** Use the dedicated Okta lab tenant for integration testing. Microsoft Entra ID is the final phase.

The Compose deployment pins OrangeHRM, MariaDB, midPoint, and PostgreSQL by image digest. Use the [HR import guide](hr-import.md) to import a synthetic employee and verify that repeat imports resolve to the same midPoint identity.
