# Joiner policy in midPoint

[Project overview](../README.md) · [HR import](hr-import.md) · [Workforce lifecycle](workforce-lifecycle.md)

The local demo separates three decisions. OrangeHRM records the hire. A lab operator checks the start date and activates the imported midPoint identity. midPoint routes Finance Reporting to the role owner. The roles are governance objects at this milestone. They will be mapped to downstream access when the application resources are connected.

```mermaid
flowchart TD
    Start{"HR start date reached?"}
    Start -->|Yes| Base["Activate and assign workforce baseline"]
    Start -->|No| Hold["Keep identity disabled"]
    Base -->|"Finance Reporting requested"| Owner{"Finance role owner decision"}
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

## Exercise both paths

1. In OrangeHRM, verify the employee's **Joined Date** in the **Job** tab and confirm that the employment record has no termination. In midPoint, locate the imported employee and confirm that it is disabled. Once the joined date has arrived, set its administrative status to **Enabled**, add a **Member** assignment to **NovaBank Workforce Baseline**, and save. Verify that the baseline appears in its assignments without an approval case.
2. On the same employee, add **NovaBank Finance Reporting** with the **Member** relation and save. Verify that a case opens and that Finance Reporting is still absent from the employee's assignments.
3. In a separate browser session, sign in as the Finance owner. Open the request from **Cases → My work items**, review the beneficiary and resource, then reject it. As the administrator, verify that the case closed and Finance Reporting is still absent. Submit a new request and approve it as the Finance owner. Confirm that the Finance role now appears on the employee and the baseline remains assigned.

For the demo evidence, capture the baseline assignment, the Finance case while pending, and the final decision and resulting assignment. The XML policy only gates new member assignments. Role removal can proceed without a Finance owner decision.

The [scheduled HR intake](hr-sync.md) can create disabled identities. Start-date verification and baseline assignment are explicit operator steps, and the Finance approval itself runs in midPoint.

[Upstream midPoint policy rules](https://docs.evolveum.com/midpoint/reference/support-4.10/roles-policies/policies/policy-rules/) and [case operations](https://docs.evolveum.com/midpoint/reference/support-4.10/interfaces/rest/endpoints/cases/).

## Request Finance Reporting from the OrangeHRM subunit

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
