# Architecture

[Project overview](../README.md) · [Workforce lifecycle](workforce-lifecycle.md) · [Roadmap](roadmap.md)

These diagrams describe the target design. Each arrow names the information or action that crosses a system boundary. The roadmap tracks deployment and verification.

## Workforce identity and governance

```mermaid
flowchart TD
    subgraph Local["Local Docker Compose"]
        HR["OrangeHRM"]
        IGA["midPoint"]
        HR -->|"Employment records via REST"| IGA
    end

    subgraph Hosted["Cloud tenants"]
        Okta["Okta Workforce"]
        Entra["Microsoft Entra ID"]
    end

    subgraph Windows["Windows Server VM"]
        AD["Active Directory"]
    end

    IGA -->|"Accounts and groups via REST / OAuth 2.0"| Okta
    IGA -->|"Accounts and groups via Microsoft Graph"| Entra
    IGA -->|"Finance membership via lab LDAPS bridge"| AD
```

| Responsibility | System |
| --- | --- |
| Employment status, job code, department, manager, and effective dates | OrangeHRM, backed by MariaDB |
| Identity correlation, assigned roles, approval history, segregation of duties, and certification | midPoint, backed by PostgreSQL |
| Account state and directory group membership | The target directory records what was actually applied. midPoint reconciles managed access against that state. |
| Sign-in and application authorization | Okta or Entra handles cloud sign-in. IIS uses Windows Authentication and checks the AD Finance group for the on-premises page. |

Nextcloud, a finance app, an employee portal, and a SCIM demo target are proposed application surfaces. The [IIS Finance example](ad-finance.md) uses Windows Authentication and a dedicated AD group. The bridge reconciles direct Finance group membership for one pre-staged AD account per run. It reads midPoint and applies changes over LDAPS only with `--apply`. IIS checks the employee’s Windows token independently. [Trace the approval, group change and sign-in](ad-finance.md#who-controls-access). Native ConnId account lifecycle provisioning remains part of the target design. Nginx is proposed for local routing. Use SAML or OIDC for sign-in and SCIM where the application supports account provisioning. Assign a single provisioning authority for each downstream entitlement before enabling a connector.

## Privileged access and evidence

```mermaid
flowchart TD
    subgraph Session["Brokered access"]
        Operator["Named operator"] -->|"Time-limited authorization"| Bastion["JumpServer"]
        Bastion -->|"SSH as nbops"| Target["Restricted settlement menu"]
        Bastion -->|"Record"| History["Session history and playback"]
    end
    subgraph Exercise["Isolated credential exercise"]
        Token["Two-minute writer token"] -->|"Scoped writes"| Bao["OpenBao KV"]
        Bao -->|"Join audit request and response"| Events["Selected event metadata"]
        Events -->|"Offline rules"| Wazuh["Wazuh logtest"]
        Wazuh -->|"Match result"| Page["Local browser report"]
    end
```

The [PAM lab](privileged-access.md) runs only when requested. Its Docker Desktop project combines the core and task processes, exposes the browser on loopback and keeps the SSH target on a private container network. It uses local JumpServer accounts and a dedicated target key. A shared workstation is a lab compromise. [Deploy the bastion separately in production](privileged-access.md#production-design). OpenBao writes disposable training data. Wazuh tests sanitized events in an isolated manager. Future work includes managing live target credentials, forwarding session metadata, and validating AD-backed sign-in.

## Non-human identity posture

```mermaid
flowchart TD
    Builder["Managed builders"] --> ISPM["Okta ISPM"]
    Chrome["Secure Access Monitor"] --> ISPM
    Falcon["CrowdStrike Falcon"] -->|"Endpoint agents and MCP servers"| ISPM
    ISPM -->|"Operator review"| Sheet["Normalized observations"]
    Assistants["NovaBank local assistants"] -->|"Custom inventory CSV"| Sheet
    Sheet --> Review["Local AI review"]
    ISPM -->|"Reduced Falcon exports"| Review
    Registry["Okta agent registry"] -->|"Optional ID check"| Review
    Review --> Decision{"Agent confirmed?"}
    Decision -->|No| Investigate["Trace activity to its source"]
    Decision -->|Yes| Access["Check owner and approved rights"]
    Access --> Change["Apply authorized changes at source"]
    Change -->|"Verify with fresh evidence"| Sheet
```

[Phase 6](ai-discovery.md) combines the available sources on the engineer's workstation. Each ISPM path requires its own integration. CrowdStrike Falcon supplies endpoint observations and, with Falcon Insight coverage, Model Context Protocol (MCP) server activity. The operator can supply reduced copies of these two ISPM views to the report. An observed link to a tool does not prove a grant, business approval or current use. Browser grants come from Secure Access Monitor. Agent records link to the optional registry only through a verified ID. Remediation stays with the authorized operator. Live source coverage and delegated access through Cross App Access require tenant validation.

The [local assistant runtime](ai-agents.md#3-explain-the-decision) makes its own tool access decisions for synthetic employees. It supplies explicit custom evidence to the review without sending data to Okta or CrowdStrike. The runtime has no access to the preloaded agents in the Okta demo tenant.

[Connected mode](okta-ispm.md) uses the Workforce org to verify registered IDs before tool execution. ISPM can separately deliver issue notifications through an isolated webhook. The diagram in the connection guide shows both live paths. A local employee selection remains a simulation.
