# Certify Finance Reporting access

[Roadmap](roadmap.md) · [Client walkthrough](client-demo.md) · [Okta reconciliation](okta-reconciliation.md)

Use this campaign to review access already granted to NovaBank employees. The Finance role owner records **Accept** or **Revoke** for each item. After the stage closes, midPoint's remediation removes assignments with a **Revoke** outcome. An Okta operator then removes the corresponding Finance group membership and verifies the result.

```mermaid
flowchart TD
    Start["Start Finance campaign"] --> Review{"Finance owner decision"}
    Review -->|Accept| Keep["Retain Finance assignment"]
    Review -->|Revoke| Remediate["Run midPoint remediation"]
    Review -->|No response| FollowUp["Follow up with owner"]
    Remediate --> Okta["Remove Finance group in Okta"]
    Okta --> Verify["Verify memberships and fresh portal sign-in"]
```

| Scope or control | Lab configuration |
| --- | --- |
| Review population | Direct Finance Reporting **Member** assignments on OrangeHRM lab identities |
| Reviewer | The owner of **NovaBank Finance Reporting** |
| Review window | Seven days, with manual stage closure available during the demo |
| Remediation | Only a final **Revoke** outcome triggers midPoint assignment removal |
| Downstream verification | Check the Okta group and compare a new reconciliation snapshot with the previous one |

## One-time setup

1. Set up [Finance Reporting and its owner](joiner-policy.md). Use a dedicated synthetic owner who is separate from the people being reviewed. Confirm this owner is the only person with the **Owner** relation for Finance Reporting in the demo.
2. As midPoint administrator, use **Configuration → Import object** to import [finance-access-reviewer.xml](../infrastructure/midpoint/certification/finance-access-reviewer.xml). Assign **NovaBank Finance Access Reviewer** to the existing Finance owner as a **Member**. This role allows the owner to open their assigned certification work and record decisions.
3. Import [finance-access-review.xml](../infrastructure/midpoint/certification/finance-access-review.xml). Confirm **NovaBank Finance Access Review** is listed under **Certification → Campaign definitions**.
4. Prepare two synthetic employees with Finance Reporting **Member** assignments and both managed Okta groups. Use one for **Accept** and one for **Revoke**. Before launching the campaign, confirm that both employees can open the Finance report after signing in afresh.

## Run the review in midPoint

1. As administrator, open **Certification → Campaign definitions** and create a campaign from **NovaBank Finance Access Review**. Open the new campaign in **Certification → Campaigns**, choose **Start campaign**, and wait for the review stage to open.
2. In the Finance owner's browser profile, open **Certification → My active campaigns → Show items**. Confirm that the items concern Finance Reporting membership. Record **Accept** for the first employee and **Revoke** for the second. Review any other in-scope items before closing the stage. An unanswered item does not authorize removal.
3. As administrator, use **Close stage**, then **Start remediation**. Wait for the campaign to close and verify that the revoked employee's Finance Reporting **Member** assignment is gone. Confirm Workforce Baseline is still present and that the accepted employee still has Finance Reporting. Record the campaign name, reviewer, decisions, and remediation status as evidence. [midPoint certification tutorial](https://docs.evolveum.com/midpoint/reference/support-4.10/certification/tutorial/)

## Apply and verify the removal in Okta

1. In rehearsal, after midPoint remediation and before the Okta change, run [Okta reconciliation](okta-reconciliation.md). The revoked employee should show **Unexpected membership** for Finance Reporting if the Okta group membership is still present.
2. In the Okta Admin Console, open **Directory → Groups → NOVABANK-FINANCE-REPORTING** and remove the revoked employee from that group. Match the user's employee number and login to the reviewed employee. Keep both employees in **NOVABANK-WORKFORCE-BASELINE** and leave the accepted employee in the Finance group.
3. Generate a new reconciliation snapshot. Confirm the revoked employee's Finance finding has cleared. Sign in to the portal in a fresh session as each employee. The revoked employee should see **Access denied** when opening the Finance report, and the accepted employee should still be able to open it. Both should still be able to sign in.

For a browser-only client demo, present the campaign, reviewer decisions, Okta group change, and fresh portal sign-ins. Open the reconciliation reports as labeled rehearsal snapshots. Use the same employee references across the campaign and downstream evidence.
