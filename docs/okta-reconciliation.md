# Reconcile NovaBank access in Okta

[Roadmap](roadmap.md) · [Okta provisioning](okta-provisioning.md) · [Client walkthrough](client-demo.md)

A fulfilled approval can still leave the directory out of sync. The reconciliation report compares the two managed Okta group rosters with the effective roles of OrangeHRM identities in midPoint. It reads both systems, shows who needs investigation, and leaves each system unchanged.

```mermaid
flowchart TD
    MidPoint["Effective midPoint roles"] --> Compare["Compare by employee number and login"]
    Okta["Okta Baseline and Finance rosters"] --> Compare
    Compare --> Check{"Memberships agree?"}
    Check -->|Yes| Match["Count matched identity"]
    Check -->|No| Finding["Record finding for review"]
```

## Generate a snapshot

1. Confirm the [midPoint export service](okta-provisioning.md#one-time-setup) can read HR identities and that `secrets/okta.json` contains the IDs of **NOVABANK-WORKFORCE-BASELINE** and **NOVABANK-FINANCE-REPORTING**. The report uses the configured API Services client and requests only `okta.groups.read`. The client must be authorized to read both groups. [Okta Groups API](https://developer.okta.com/docs/api/openapi/okta-management/management/tags/group)
2. From the repository root, use the Python environment already configured for Okta provisioning. Enter the midPoint password for `okta-export.service` when prompted.

   ```powershell
   python scripts/reconcile_okta.py --output secrets/reconciliation-before.html
   ```

3. Open `secrets/reconciliation-before.html` in a browser. Use a new filename for each run. Each report contains a timestamp, counts, and identity references. The report omits names, work emails, and credentials. Keep it with the other local files under `secrets/`.

| Finding | What it means |
| --- | --- |
| Missing membership | An enabled employee has the governed role in midPoint and is absent from that Okta group. Check account staging or provisioning. |
| Unexpected membership | A correlated account is in a managed group even though midPoint no longer expects that membership. |
| Unlinked Okta member | The group contains an account with no matching OrangeHRM employee number in midPoint. |
| Ambiguous identity | More than one record in either source uses the employee number. |
| Login mismatch | The employee number matches, but the Okta login and midPoint work email do not agree. |
| Unknown midPoint status | midPoint did not return a recognized effective status for the employee. |

The expected Finance membership requires an enabled midPoint identity with Workforce Baseline and the Finance Reporting **Member** role. **Owner** assignments do not grant Finance access. This check compares group rosters. It cannot determine whether a missing membership came from a missing account, an inactive account, or an account outside both groups. Existing portal sessions are independent of this snapshot. Run a second check following resolution or a concurrent change.

The command exits with `0` for a completed scan with no findings, `2` for a completed scan with findings, or `1` for an incomplete scan such as a failed API call. A failed read does not produce a new report.

## Show drift in the browser

1. In rehearsal, use a synthetic employee whose Finance owner has already approved the role, with the employee active in Okta and still waiting for the Finance group. Generate the first report. It should show **Missing membership** for Finance Reporting. Open the employee portal in a fresh session to confirm the report is denied.
2. Run the existing [approval handoff](client-demo.md#engineer-rehearsal) for this employee. Once the handoff verifies group membership, generate a second snapshot.

   ```powershell
   python scripts/reconcile_okta.py --output secrets/reconciliation-after.html
   ```

3. During the presentation, show the first and second reports side by side and identify them as rehearsal snapshots. Find the same employee reference in the first report and show that the finding is absent from the second. Sign in freshly as that employee and open the Finance report.

This workflow records evidence for access review, investigation, and verification after remediation. Operators grant or revoke access using the corresponding [joiner](okta-provisioning.md), [mover](mover.md), or [leaver](leaver.md) procedure.
