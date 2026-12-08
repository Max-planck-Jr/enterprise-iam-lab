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
| Sign-in and application authorization | Okta or Entra authenticates the user. Each app enforces its entitlements. |

Nextcloud, a finance app, an employee portal, and a SCIM demo target are proposed application surfaces. The [IIS Finance example](ad-finance.md) uses Windows Authentication and a dedicated AD group. The lab bridge manages direct Finance group membership for pre-staged AD accounts. Native ConnId account lifecycle provisioning remains part of the target design. Nginx is proposed for local routing. Use SAML or OIDC for sign-in and SCIM where the application supports account provisioning. Assign a single provisioning authority for each downstream entitlement before enabling a connector.

## Privileged access and evidence

```mermaid
flowchart TD
    Operator["Authorized lab operator"] -->|"Request privileged session"| Bastion["JumpServer"]
    Bastion -->|"Broker SSH or RDP"| Target["Managed lab host"]
    OpenBao["OpenBao"] -->|"Issue or rotate managed credentials"| Target
    Bastion -->|"Send session metadata"| Wazuh["Wazuh"]
```

JumpServer records eligible sessions. Wazuh collects selected audit events as collectors are configured, including governance and authentication events from earlier milestones. The AD-backed authentication approach for JumpServer and OpenBao is proposed and will be validated during the PAM milestone.

## Non-human identity posture

```mermaid
flowchart TD
    Sources["Supported identity sources"] -->|"Discover identities and posture"| ISPM["Okta ISPM"]
    ISPM -->|"Surface findings for review"| Review{"Owner decision"}
    Review -->|"Excess access confirmed"| Remediate["Revoke access or rotate credentials"]
    Review -->|"Access justified"| Evidence["Record decision and evidence"]
    Remediate --> Evidence
    Remediate -->|"Reassess posture"| ISPM
```

The proposed review connects ownership and access decisions to midPoint where the identity is governed there, credential remediation to OpenBao where applicable, and audit evidence to Wazuh. ISPM availability is confirmed for the lab tenant. Supported discovery sources and delegated AI-agent access via XAA require tenant validation. Any handoff shown here may begin as a documented operator step.
