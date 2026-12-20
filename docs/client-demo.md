# Present the NovaBank IAM lab

[Project overview](../README.md) · [Engineer setup](#engineer-rehearsal) · [Workforce lifecycle](workforce-lifecycle.md)

The audience sees who requested access, who approved it, and what the employee can open. Present from the employee portal and midPoint approval screens. Prepare the environments and run the integration commands during rehearsal.

## Six-minute browser walkthrough

| Scene | What to show | What to say |
| --- | --- | --- |
| Joiner | In the portal, show a synthetic Finance joiner with a pending Finance request. Open the employee home page, then try **Open report** and show the denial. | “The employee already has normal workforce access. Opening a Finance report needs separate approval.” |
| Approval | In midPoint, switch to the Finance role owner's browser profile. Open **Cases → My work items**, review the beneficiary and requested role, then approve. | “The Finance owner decides who receives this access. midPoint records the decision.” |
| Verified grant | Open the status tab and wait for **Finance access verified in Okta**. Sign out of the employee portal and sign in again as the same employee. Open the report. | “This is the result once the approved Finance grant has reached the portal.” |
| Mover | Show a prepared transfer example. The employee home page opens, and **Open report** is denied. | “Moving out of Finance removes Finance access and preserves the employee's normal access.” |
| Leaver | Show a prepared leaver in a fresh browser session. Launch the portal and show that the employee can no longer sign in. | “Once the departure is effective and processed, the employee loses access.” |

The approval case shows who made the decision. The status tab shows when Okta confirms the group membership. The fresh portal session shows the employee's resulting access. You can show all three screens with one presenter.

```mermaid
flowchart TD
    A["Finance owner decides in midPoint"] --> B{"Finance Member role granted?"}
    B -->|Yes| C["Check active workforce account"]
    B -->|Awaiting role| D["Portal report stays restricted"]
    C --> E{"Okta confirms Finance membership?"}
    E -->|Yes| F["Open report in fresh portal session"]
    E -->|Unconfirmed| G["Show retry status"]
```

## Show a conflicting role request

Use the [Finance segregation-of-duties walkthrough](finance-sod.md#show-the-control-in-the-browser) to show a conflicting role request being blocked. Then show an eligible employee's Payment Release request going to its role owner after the original Finance access has been removed and verified.

## Show how access drift is detected

Use two prepared [Okta reconciliation snapshots](okta-reconciliation.md#show-drift-in-the-browser) to show a missing Finance group membership and the result after it has been resolved. Use the same employee in both snapshots and sign in freshly to confirm the portal outcome.

## Show a Finance access review

Use the [Finance access review walkthrough](finance-access-review.md) to show a role owner retaining one employee's Finance access and revoking another's. Present the closed campaign, the Okta membership change, and the two employees' fresh portal sign-ins.

## Show on-premises access

Use the [AD and IIS walkthrough](ad-finance.md#6-demonstrate-grant-and-revocation) to rehearse with one synthetic employee. Keep the midPoint case, AD group Members tab and employee browser ready. Keep administration and employee sessions separate.

| Show the audience | Explain the decision |
| --- | --- |
| A signed-in employee is denied and absent from the Finance group | A Windows account alone does not grant access to financial reports. |
| The Finance owner approves in midPoint | Approval records who authorized access. Provisioning is still pending. |
| Refresh the AD group and open the page in a fresh employee session | Once the bridge confirms membership, IIS allows the employee to see the Finance page. |
| Remove the role, verify group removal and repeat the fresh sign-in | The Windows account still works. Finance access has ended. |

An engineer must preview and apply each AD change between scenes. For a command-free presentation, prepare verified snapshots of each stage during rehearsal and label them as recorded evidence. The Okta worker does not update AD. [Resolve connectivity and sign-in issues before presenting](ad-troubleshooting.md).

## Show a controlled session

Prepare the [PAM rehearsal](privileged-access.md) in advance. On a smaller workstation, generate the credential report first, let the temporary containers exit, then start JumpServer. The demo needs no additional VM. Explain that a [production bastion](privileged-access.md#production-design) runs separately from managed systems. Use separate browser profiles for administration and the operator. Keep installation output and private keys off screen.

1. Show that the operator cannot see the settlement asset. Open the narrow authorization in the admin view and show its expiry.
2. Enable the rule. In the operator browser refresh Web Terminal and open **ops01**. Select **1** to view the synthetic settlement and **2** to close. The operator never handles a server password.
3. Show the session ID, operator and playback in the audit view. Disable the rule and confirm that a fresh connection is unavailable.
4. Open the separately generated [credential report](privileged-access.md#4-test-credential-scope-and-monitoring). Show the two permitted versions and the blocked write. Explain that this is a separate policy test using synthetic data. Only discuss Wazuh matches if the report was generated with the optional rule test. The results cover these credential events only.

## AI agent review

### Interactive demonstration

Launch the [three NovaBank assistants](ai-agents.md) before presenting. Stay in the browser. The employees, data, agent registry and reviewer decisions are local to the exercise.

1. As Alex, compare quarterly revenue with the Finance Assistant. Switch to Robin and repeat. Ask the audience why the same assistant gave a different answer.
2. As Alex, request a leave balance from the HR Assistant. Delegate access, repeat, revoke it and show the denial. Explain that this is a local example of a limited grant.
3. Run the Shadow Assistant. Open the review to see the previously unknown workload. Confirm the denial, disable the workload and retry. The control now blocks launch. Distinguish the local evidence from the separate Okta sample tenant.

### Optional tenant check

Use [connected mode](okta-ispm.md) after rehearsal. Show **Okta · last check** after an agent request. Show ISPM deliveries only when configured and verified. Distinguish the live registration check from the synthetic employee and synthetic data. A local shadow finding does not prove endpoint discovery. Leave all tenant configuration and secret material off screen.

### Static alternative

Prepare the [synthetic report](ai-discovery.md) before the meeting. Open the **Initial review** tab and keep the synthetic banner visible.

1. Select **Agents only**. Expand **Finance Briefing** to show who approved read access. Open **Payment Assistant** to show the extra payment permission.
2. Open **Local Research Bot**. Explain that the security review found a running agent that was explicitly denied. Scroll to **CrowdStrike Falcon · ISPM observations**. Show the endpoint alias and the linked MCP server. The agent record shows where the tool was seen. The separate security decision explains why the access was denied.
3. Choose **After remediation**. Show that payment write access is gone and the local bot has been disabled. Filter **Needs attention**. The browser consent still needs a decision. The historical Falcon observation remains visible after containment. Point to **Evidence coverage** to explain why an unmonitored source remains a gap.

Use this closing question with clients. “Who would own the investigation if an AI tool could read Finance mail today?”

## Engineer rehearsal

1. Start the [local stack](local-installation.md), check [the Okta provisioning configuration](okta-provisioning.md), and start the [employee portal](employee-portal.md). Verify direct sign-in and the dashboard tile from the workstation hosting the lab.
2. Prepare synthetic identities for these demo states. Keep the Finance role owner on a separate browser profile.

   | Identity state | Rehearsal check |
   | --- | --- |
   | Pending Finance joiner | Okta account is active. The employee has Workforce Baseline and can sign in. The Finance owner has an open work item. The report is denied. |
   | Approved Finance example | Use a separate rehearsal identity to confirm that a fresh portal sign-in opens the report after approval. |
   | Mover | After the [Finance transfer](mover.md) is verified, a fresh sign-in opens the portal and the report is denied. |
   | Leaver | After [revocation](leaver.md), a fresh sign-in fails. Use a fresh browser session because an existing portal session can remain usable until it expires. |

3. Rehearse the midPoint approval with a separate throwaway request. Leave the live demo request pending. Prepare the browser profiles and screenshots using synthetic data.
4. From the repository root, start the worker in a dedicated terminal with the same Python environment, API Services integration, and `secrets/okta.json` used for [Okta provisioning](okta-provisioning.md). Replace `7` with the internal OrangeHRM number for the pending synthetic employee.

   ```powershell
   python scripts/approval_worker.py --employee 7
   ```

   On Windows, use `& ".\.venv\Scripts\python.exe" scripts/approval_worker.py --employee 7` if you have a project virtual environment and it is inactive. Enter the local midPoint password you created for `okta-export.service` when prompted. Keep the terminal running during the demo.

5. Open [Finance access status](http://127.0.0.1:8083/) on the machine running the worker. Before approval, the screen should say **Waiting for Finance role**. It follows the effective midPoint assignment, so check **Cases → My work items** in midPoint for the case decision. The worker polls every 15 seconds by default and the status page refreshes every five seconds until verification succeeds.
6. Rehearse with the separate test identity first. If you see **Verification incomplete. Retrying**, check the worker terminal for the reason. Verify the app can be opened with a fresh sign-in after the status reports success. Stop the worker with **Ctrl+C** after the demo. You can restart it with another employee number for the next presentation.

## Operating the integration

The worker handles one explicitly selected synthetic employee per run. It reads midPoint using the existing export service and checks for an enabled identity, Workforce Baseline, and the Finance Reporting Member role. It requires a correlated active Okta account with baseline membership. It then verifies or adds the Finance group using the Okta API and stops polling after verification. [Okta Groups API](https://developer.okta.com/docs/api/openapi/okta-management/management/tags/group)

| Lifecycle step | NovaBank today | Acceptance check for unattended operation |
| --- | --- | --- |
| HR intake and Finance request creation | HR intake can run on a schedule. Finance request creation has a separate command that can be scheduled. | An HR change creates one correlated identity or one eligible approval case. |
| Finance approval | The Finance owner acts in midPoint. | An approved case records the owner decision and persists the new assignment. |
| Okta apply after approval | The demo worker verifies Finance membership and displays the result in a local browser. | Approval leads to verified membership for the selected employee. An incomplete check remains visible for retry. |
| Mover and leaver | An operator runs the relevant command after the effective HR change. | An unattended run recognizes the change, applies verified removals, and reports incomplete revocations. |

MidPoint offers native resource mappings and synchronization when compatible resources are configured. A background worker can also run the existing bridge for integrations that need custom API handling. Either path should keep privileged credentials server-side, record outcomes, and show an incomplete operation as pending or failed until the target is verified. For the live Finance demo, the acceptance test is a sequence of browser actions from approval to verified employee access. Prepare mover and leaver examples during rehearsal. [midPoint resource configuration](https://docs.evolveum.com/midpoint/reference/support-4.10/admin-gui/resource-wizard/) · [midPoint synchronization tasks](https://docs.evolveum.com/midpoint/reference/support-4.10/tasks/synchronization-tasks/)
