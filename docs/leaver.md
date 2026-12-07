# Revoke access for a NovaBank leaver

[Project overview](../README.md) · [Workforce lifecycle](workforce-lifecycle.md) · [Okta provisioning](okta-provisioning.md)

The leaver command handles one employee at a time. OrangeHRM provides the effective termination date. midPoint keeps the identity and its role history, with administrative activation disabled. Okta blocks new sign-ins for an active account by suspending it. The command also requests revocation of Okta sessions and OAuth tokens for active or suspended accounts, and removes the two managed NovaBank groups.

```mermaid
flowchart TD
    H["Read OrangeHRM termination record"] --> E{"Date reached?"}
    E -->|No| N["Leave access as is"]
    E -->|Yes| M["Disable midPoint identity"]
    M --> O["Correlate and suspend active Okta account"]
    O --> R["Revoke Okta sessions and remove managed groups"]
    R --> V["Verify account status and group removal"]
```

## One-time setup

1. Reuse the [authorized HR sync](hr-sync.md) from the workstation account that will run this command. That authorization must be able to read the employee and their termination record in OrangeHRM.
2. In midPoint, import [NovaBank Leaver Service](../infrastructure/midpoint/leaver/leaver-role.xml) through **Configuration → Import object**. Create a synthetic service account named `leaver.service`, set a local password, and assign the role as **Member**. The account can search OrangeHRM-correlated identities and change administrative activation. Use this password when prompted for the **midPoint leaver password**.
3. Reuse your [Okta API Services configuration](okta-provisioning.md) in `secrets/okta.json`. The current OAuth scope set covers suspension, session revocation, and group removal. In the service app's **Admin Roles**, verify its delegated role includes user suspension, clearing sessions, user lookup and group membership removal for the demo resources. The service app needs to be able to look up and read the employee after removing the two groups. [Okta delegated permissions](https://developer.okta.com/docs/api/openapi/okta-management/guides/permissions) · [Okta user session revocation](https://developer.okta.com/docs/api/openapi/okta-management/management/tags/usersessions/other/revokeusersessions)

## Run the demo

1. Use a synthetic employee who completed the [joiner and portal walkthrough](employee-portal.md). Verify the employee has an active Okta account and can use the portal.
2. In OrangeHRM, go to **PIM → Employee List → employee → Job → Terminate Employment**. Select a reason and enter today's date or an earlier date. Save the termination. The script compares the effective date with the date on the workstation. A future termination or an employee without a termination record prints `TERMINATION_NOT_EFFECTIVE` and leaves access as is. [OrangeHRM termination documentation](https://starterhelp.orangehrm.com/hc/en-us/articles/360018657539-How-to-Terminate-an-Employee-with-a-Future-Date)
3. From the repository root, preview the plan. Replace `7` with that employee's OrangeHRM internal employee number.

   ```powershell
   python scripts/revoke_employee.py --employee 7
   ```

   On Windows, if you use the project virtual environment, replace `python` with `& '.\.venv\Scripts\python.exe'`. The preview should show `HR_TERMINATION_CONFIRMED`, followed by the planned disablement and any applicable Okta actions.

4. Apply the plan after checking the preview. The apply run reads the termination again before the first change.

   ```powershell
   python scripts/revoke_employee.py --employee 7 --apply
   ```

5. Verify the following outcomes.

   | Target | What to check |
   | --- | --- |
   | midPoint | `MIDPOINT_DISABLED` or `MIDPOINT_ALREADY_DISABLED`. The employee's effective status is **Disabled**. |
   | Okta | `OKTA_STATUS SUSPENDED` for a previously active account, an acknowledged `OKTA_SESSIONS_REVOKED`, and `OKTA_MANAGED_GROUPS_ABSENT`. In **Directory → People**, verify the account status and the absence of Workforce Baseline and Finance Reporting. |
   | Portal | A fresh sign-in is denied. An already-open portal session can remain usable until its own expiry, up to 10 minutes from sign-in. Test both a fresh browser session and the existing session after expiry. |

A staged Okta account stays staged and loses any managed groups. Suspended and deprovisioned accounts keep their status. Other lifecycle states require operator review. Okta's suspension endpoint supports active accounts, and Okta session revocation is separate from application session expiry. [Okta suspension](https://developer.okta.com/docs/api/openapi/okta-management/management/tags/userlifecycle/other/suspenduser) · [Okta session revocation](https://developer.okta.com/docs/api/openapi/okta-management/management/tags/usersessions/other/revokeusersessions)

## Recover after an interrupted run

If an Okta operation fails after midPoint was disabled, correct the specific issue and rerun `--apply`. The command checks current state, skips completed disablement and suspension, retries session revocation for suspended users, and verifies the managed groups are absent. An ambiguous account match or a missing Okta account stops the run for review. Review the terminal output alongside the midPoint audit trail and Okta System Log.

The command removes the two NovaBank group memberships and preserves the midPoint identity and role assignments for audit. Review those assignments before any future rehire or reactivation. Run this command explicitly when the departure becomes effective. The lab's scheduled HR intake is a separate job.
