# Finance segregation of duties

[Roadmap](roadmap.md) · [Finance mover](mover.md) · [Demo walkthrough](client-demo.md)

A NovaBank employee can independently review Finance reports or release payments. Holding both roles would allow the same employee to release a payment and review it. midPoint blocks the second role in either direction and keeps the existing assignments. Once the conflict is cleared, the replacement role still follows its own approval workflow.

```mermaid
flowchart TD
    Request["Request replacement role"] --> Check{"Conflicting role assigned?"}
    Check -->|Yes| Block["Block request"]
    Block --> Remove["Remove old role and verify target"]
    Remove --> Request
    Check -->|No| Review{"Role owner approves?"}
    Review -->|Yes| Grant["Grant midPoint role"]
    Review -->|No| Deny["Keep existing access"]
```

| Role | Approval | Lab enforcement |
| --- | --- | --- |
| NovaBank Finance Reporting | Finance Reporting owner | midPoint membership governs the Okta Finance group and the portal report. |
| NovaBank Payment Release | Payment Release owner | midPoint enforces the exclusion and approval. Payment Release is a governance role awaiting a downstream application mapping. |

The policy is embedded in the [Payment Release role XML](../infrastructure/midpoint/sod/payment-release.xml). It references the existing Finance Reporting role by OID and uses an exclusion with enforcement. The Finance Reporting XML can stay installed as-is. [midPoint 4.10 role exclusions](https://docs.evolveum.com/midpoint/reference/support-4.10/roles-policies/policies/segregation-of-duties/)

## Set up the lab

1. Confirm **NovaBank Finance Reporting** is present under **Roles → All roles**. Follow the [joiner setup](joiner-policy.md) if it is missing.
2. As the midPoint administrator, go to **Configuration → Import object**, select [payment-release.xml](../infrastructure/midpoint/sod/payment-release.xml), and import it. Open **NovaBank Payment Release** under **Roles → All roles** to confirm the import.
3. Create a synthetic Payment Release owner in midPoint with a local password and assign the built-in **Approver** role, following the [Finance owner setup](joiner-policy.md). Add **NovaBank Payment Release** to the owner's assignments with relation **Owner**. Use an owner distinct from the requester, beneficiary, and Finance Reporting owner.

## Show the control in the browser

1. Choose a synthetic employee who holds **NovaBank Workforce Baseline** and **NovaBank Finance Reporting** as a **Member**. Open the employee's **Assignments** in midPoint, add **NovaBank Payment Release** with relation **Member**, and save. Expect a policy violation. Reopen the employee record and confirm the two original roles are still present and Payment Release is absent.
2. Follow the [Finance mover walkthrough](mover.md) to process an eligible transfer out of Finance. During rehearsal, verify both the Finance membership removal in Okta and the report denial after a fresh portal sign-in. Workforce Baseline should still allow portal sign-in. For a live browser walkthrough, prepare a second employee whose transfer is already verified and identify that employee when switching examples.
3. Request **NovaBank Payment Release** for the employee whose old access has been removed. Switch to the Payment Release owner's session, open **Cases → My work items**, review the beneficiary and role, and approve. Return to the beneficiary's record and verify the Payment Release **Member** assignment.
4. Attempt to add **NovaBank Finance Reporting** to the employee who now holds Payment Release. The same exclusion should block the request. The employee retains Workforce Baseline and Payment Release.

The midPoint exclusion checks role assignments. Use the mover's target verification before requesting the replacement role. The employee's midPoint assignments alone do not prove that the Okta Finance group was removed.

The [Compose workflow](../.github/workflows/compose-smoke.yml) tests the two role assignment orders, the existing role and baseline after denial, and the replacement role owner's approval after role removal against live midPoint. The workflow uses disposable synthetic identities.
