# Joiner policy in midPoint

[Project overview](../README.md) · [HR import](hr-import.md) · [Workforce lifecycle](workforce-lifecycle.md)

| Step | Who acts in the current lab |
| --- | --- |
| Import employee and optionally sync profile fields | The HR intake command runs on demand or through an enabled Windows task. |
| Check the start date, enable the identity, and assign Workforce Baseline | A lab operator performs these steps in midPoint. |
| Check Finance eligibility and submit the role request | The `request-finance --apply` command evaluates OrangeHRM subunit membership and opens the case when it runs. The operator can launch this command or schedule it separately. |
| Approve or reject the request | The Finance owner decides in midPoint. Approval assigns the midPoint role. |

This walkthrough ends at midPoint role assignment. Continue with [Okta provisioning](okta-provisioning.md) or [AD and IIS reconciliation](ad-finance.md).

```mermaid
flowchart TD
    Start{"HR start date reached?"}
    Start -->|Yes| Base["Activate and assign workforce baseline"]
    Start -->|No| Hold["Keep identity disabled"]
    Base --> Check{"Eligible Finance subunit?"}
    Check -->|"Yes and request command runs"| Owner
    Check -->|No| Skip["Skip Finance request"]
    Owner{"Finance role owner decision"}
    Owner -->|Approve| Finance["Assign Finance Reporting"]
    Owner -->|Reject or no owner| Deny["Withhold Finance Reporting"]
```

| Role | Decision |
| --- | --- |
| NovaBank Workforce Baseline | Pre-authorized for an eligible new starter. The operator assigns it at the controlled activation step. |
| NovaBank Finance Reporting | Every new assignment goes to the role owner. If multiple owners are configured, all must approve. An empty owner list rejects the request. |

## Load the policy and add a role owner

1. Sign in to midPoint as the lab administrator. Under **Configuration → Import object**, import [Workforce Baseline](../infrastructure/midpoint/joiner/workforce-baseline.xml) and [Finance Reporting](../infrastructure/midpoint/joiner/finance-reporting.xml).
2. In midPoint, create a separate synthetic account for the person acting as Finance owner. Give it a local password and assign the built-in **End user** and **Approver** roles so it can sign in and work on its assigned cases.
3. On the Finance owner's user record, add an assignment to **NovaBank Finance Reporting** using the **Owner** relation. Make sure the relation is **Owner** in the saved assignment. This designates the approver for normal **Member** assignments to Finance Reporting. Use a Finance owner distinct from the requester and the employee for this scenario.

## Request Finance Reporting from the OrangeHRM subunit

First, verify **Joined Date** in OrangeHRM and confirm no termination is recorded. Open the imported identity in midPoint, enable it when the start date has arrived, and assign **NovaBank Workforce Baseline** with the **Member** relation. Saving that baseline assignment takes effect without a Finance approval case.

The Finance request command can then select the employee automatically. The midPoint administrator does not have to add the Finance Reporting role by hand.

1. Import [NovaBank Finance Request Service](../infrastructure/midpoint/joiner/finance-requester.xml) in midPoint. Create a separate enabled user named `finance-request.service` with that role as **Member**. Keep the existing Finance owner configured. The request service can submit the Finance member request and read its history.
2. Find the internal `subunit.id` for Finance in OrangeHRM job details. After a profile sync, you can also read **HR Subunit ID** under **Extension** on a known Finance employee in midPoint. Use your own value.
3. Preview and apply from the same Windows account that authorized [HR intake](hr-sync.md). Replace `5` with the Finance subunit ID for this instance. Each command prompts for the dedicated requester password.

```powershell
python scripts/sync_employees.py request-finance --subunit-id 5 --midpoint-user finance-request.service
python scripts/sync_employees.py request-finance --subunit-id 5 --midpoint-user finance-request.service --apply
```

The command reads fresh HR job details. The employee must have the mapped subunit, a joined date through the workstation's current date, no termination marker, and an effectively enabled midPoint identity. A preview prints `WOULD_REQUEST`; an apply prints `REQUESTED` once an open case is confirmed. The native midPoint policy remains responsible for authorization and the Finance owner makes the decision.

An open case, an existing role membership, or closed case history suppresses resubmission. A rejected request stays rejected. Any deliberate re-request after case history is an operator decision. A missing or changed Finance approval rule stops the command before submitting requests. This joiner command leaves role removal and department-change handling to the mover workflow.

The existing HR intake task runs separately. The Finance command shares its OrangeHRM refresh-token state and file lock. For unattended runs, supply `NOVABANK_REQUESTER_PASSWORD` through the job's runtime environment. Run the two commands sequentially so they can both use the same token state.

### Check the outcome

| Output | Meaning |
| --- | --- |
| `UNMAPPED` | The employee's OrangeHRM subunit ID is missing or differs from the Finance ID passed to the command. |
| `FUTURE_START` or `START_DATE_UNKNOWN` | The HR start date is in the future or is unavailable. |
| `NOT_IMPORTED` or `NOT_ACTIVE` | The identity needs importing or operator activation before it can request Finance Reporting. |
| `WOULD_REQUEST` | The preview found an eligible employee. Apply to submit. |
| `REQUESTED` or `PENDING` | An approval case is open. The Finance owner can review it under **Cases → My work items**. |
| `ALREADY_ASSIGNED`, `REJECTED`, or `CASE_HISTORY` | The workflow suppresses repeat submission. Review assignments or case history as appropriate. |

After approval, check the employee's **Assignments** for **NovaBank Finance Reporting**. To verify the rejection path for the automated flow, use a second synthetic employee and check that another run leaves the rejected case closed without granting the role.

## Optional manual policy test

1. In OrangeHRM, verify the employee's **Joined Date** in the **Job** tab and confirm that the employment record has no termination. In midPoint, locate the imported employee and confirm that it is disabled. Once the joined date has arrived, set its administrative status to **Enabled**, add a **Member** assignment to **NovaBank Workforce Baseline**, and save. Verify that the baseline appears in its assignments without an approval case.
2. On the same employee, add **NovaBank Finance Reporting** with the **Member** relation and save. Verify that a case opens and that Finance Reporting is still absent from the employee's assignments.
3. In a separate browser session, sign in as the Finance owner. Open the request from **Cases → My work items**, review the beneficiary and resource, then reject it. As the administrator, verify that the case closed and Finance Reporting is still absent. Submit a new request and approve it as the Finance owner. Confirm that the Finance role now appears on the employee and the baseline remains assigned.

For the manual test evidence, capture the baseline assignment, the Finance case while pending, and the final decision and resulting assignment. The XML policy only gates new member assignments. Role removal can proceed without a Finance owner decision.

The [scheduled HR intake](hr-sync.md) can create disabled identities. Start-date verification and baseline assignment are explicit operator steps, and the Finance approval itself runs in midPoint.

[Upstream midPoint policy rules](https://docs.evolveum.com/midpoint/reference/support-4.10/roles-policies/policies/policy-rules/) and [case operations](https://docs.evolveum.com/midpoint/reference/support-4.10/interfaces/rest/endpoints/cases/).
