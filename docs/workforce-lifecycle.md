# Workforce lifecycle

[Project overview](../README.md) · [Architecture](architecture.md) · [Roadmap](roadmap.md)

## Joiner and Finance Reporting approval

The [current local walkthrough](joiner-policy.md) imports a disabled identity. A lab operator checks the start date, activates the identity, and applies the Workforce Baseline. The separate Finance request command checks the OrangeHRM subunit and submits the request when invoked. The Finance owner approves or rejects the resulting case in midPoint.

The [Okta provisioning walkthrough](okta-provisioning.md) stages the demo account and assigns groups based on effective midPoint roles. The [employee portal walkthrough](employee-portal.md) shows manual Okta activation, sign-in, and group-based application enforcement.

```mermaid
sequenceDiagram
    participant H as OrangeHRM
    participant M as midPoint
    participant R as Finance role owner
    participant O as Okta Workforce
    participant A as NovaBank apps

    H->>M: Supply employee ID, job code, manager, and start date
    M->>M: Correlate identity and verify eligibility
    M->>O: Provision account and baseline portal group
    O-->>A: Make employee portal access available
    M->>R: Request Finance Reporting approval
    alt Approved and policy checks pass
        R-->>M: Record approval
        M->>O: Assign Finance Reporting group
        O-->>A: Expose entitlement to Finance app
    else Request denied
        R-->>M: Record denial
    else Request pending
        M->>M: Keep request open and withhold Finance entitlement
    end
```

The employee portal is approved once through a standing policy. The Finance role owner approves each Finance Reporting request in the first demo. The app enforces the resulting entitlement. A provisioning failure after approval stays open for retry or investigation until the target state is verified.

## Mover and segregation of duties

The [Finance mover walkthrough](mover.md) removes Finance Reporting after a confirmed transfer and preserves Workforce Baseline. The diagram below also shows the planned checks for granting a conflicting destination role.

```mermaid
flowchart TD
    H["Effective HR transfer"] --> M["Recalculate access and remove obsolete roles"]
    M --> T{"Conflicting target access removed?"}
    T -->|No| B["Hold new grant and investigate"]
    T -->|Yes| P{"New entitlement approved?"}
    P -->|Pending| W["Wait for decision"]
    P -->|Denied| D["Close request"]
    P -->|Approved| G["Grant new entitlement and verify"]
```

For a move from Payment Creator to Payment Approver, the new entitlement requires both role-owner approval and confirmation that conflicting access was removed downstream. Approval and removal may proceed independently. A temporary handover exception requires justification, an owner, an expiry date, and a segregation-of-duties check.

## Leaver and revocation

Run the [leaver command](leaver.md) when the OrangeHRM termination becomes effective. It disables the midPoint identity, suspends an active Okta account, requests revocation of Okta sessions and user OAuth tokens, and verifies removal of the two managed groups. Previously issued portal sessions expire on their own timer. Review any partial result before retrying. Handle reactivation through a separate access decision.

## Demo evidence

| Scenario | Expected evidence |
| --- | --- |
| Joiner pending | Active baseline access, an open approval case, and denied access to Finance Reporting |
| Joiner approved | Role-owner decision, target entitlement assignment, and successful report access |
| Mover removal failure | Old entitlement still present in the target, new entitlement withheld, and a failure visible to the operator |
| Leaver | Effective departure, disablement and entitlement removal results per target, and session revocation results where supported |
