# Move an employee out of Finance

[Project overview](../README.md) · [Workforce lifecycle](workforce-lifecycle.md) · [Finance approval](joiner-policy.md)

This scenario covers one active employee transferring from Finance to another OrangeHRM subunit. The command removes the employee's **Finance Reporting** member assignment in midPoint, then removes **NOVABANK-FINANCE-REPORTING** in Okta. Both systems retain Workforce Baseline, so the employee can still sign in to the portal. The existing Finance approval case history stays available for audit.

```mermaid
flowchart TD
    H["Read current OrangeHRM job details"] --> E{"Expected non-Finance subunit?"}
    E -->|No| N["Stop and review"]
    E -->|Yes| M["Remove Finance member assignment"]
    M --> V{"midPoint Finance absent?"}
    V -->|No| N
    V -->|Yes| O["Remove Okta Finance group"]
    O --> P["Verify baseline and test portal"]
```

## One-time setup

1. Reuse the [authorized HR sync](hr-sync.md) and [Okta API Services configuration](okta-provisioning.md) from the workstation that runs the lab.
2. In midPoint, import [NovaBank Finance Mover](../infrastructure/midpoint/mover/finance-mover-role.xml). Create a separate enabled account named `finance-mover.service`, set a local password, and assign the role as **Member**. The account can read HR identities and Finance case status, and remove direct Finance Reporting member assignments. Enter its password at the **midPoint mover password** prompt. [midPoint assignment authorization](https://docs.evolveum.com/midpoint/reference/master/security/authorization/configuration/)
3. Verify that the Okta API Services app can read the employee and remove members from the Finance group. The existing OAuth grants include `okta.groups.manage`. Any additional delegation needed is configured in the app's Admin Roles for the lab resources. [Okta group membership API](https://developer.okta.com/docs/api/openapi/okta-management/management/tags/group)

## Run the transfer demo

1. Pick a synthetic employee with **Workforce Baseline** and **Finance Reporting** in midPoint and the corresponding groups in Okta. Sign in once and verify that the Finance report opens.
2. Note the Finance subunit's internal ID. After the transfer takes effect, update **PIM → Employee List → employee → Job → Sub Unit** in OrangeHRM and save. Note the destination subunit's internal ID. Use the same Finance ID configured for [Finance requests](joiner-policy.md#request-finance-reporting-from-the-orangehrm-subunit). The destination ID is available in the employee's OrangeHRM job-details result as `subunit.id` or in midPoint as **HR Subunit ID** after profile sync.
3. Preview from the repository root. Replace the employee number and both example IDs. Run this only once the transfer is effective. The script checks the employee's current HR subunit and employment status.

   ```powershell
   python scripts/move_employee.py --employee 7 --finance-subunit-id 5 --destination-subunit-id 9
   ```

   An employee with both grants should show `HR_DESTINATION_CONFIRMED`, `WOULD_REMOVE_MIDPOINT_FINANCE`, and `WOULD_REMOVE NOVABANK-FINANCE-REPORTING`.

4. Run the same command with `--apply`. The command rechecks the HR destination before any write, verifies Finance role removal in midPoint, and verifies Finance group removal in Okta. A repeat run should show the Finance assignment and group are already absent.
5. Sign out of the portal and sign in again. The portal should open and the Finance report should return **HTTP 403**. A previously issued portal session can retain its original claims until expiry, up to 10 minutes from sign-in.

If midPoint reports an open Finance case, resolve it before retrying so a stale approval cannot grant access after the transfer. If it reports an indirect assignment, review the role path. If Okta fails after midPoint succeeds, correct the Okta error and rerun `--apply`. Both sides can be observed independently, and the script skips completed removals.

This command removes access from the previous role. A destination role, a return to Finance after prior approval history, and segregation-of-duties checks require their own governance decision. The mover is run on demand.
