# Present the NovaBank IAM lab

[Project overview](../README.md) · [Engineer setup](#engineer-rehearsal) · [Workforce lifecycle](workforce-lifecycle.md)

The audience sees who requested access, who approved it, and what the employee can open. Present from the employee portal and midPoint approval screens. Prepare the environments and run the integration commands during rehearsal.

## Six-minute browser walkthrough

| Scene | What to show | What to say |
| --- | --- | --- |
| Joiner | In the portal, show a synthetic Finance joiner with a pending Finance request. Open the employee home page, then try **Open report** and show the denial. | “The employee already has normal workforce access. Opening a Finance report needs separate approval.” |
| Approval | In midPoint, switch to the Finance role owner's browser profile. Open **Cases → My work items**, review the beneficiary and requested role, then approve. | “The Finance owner decides who receives this access. midPoint records the decision.” |
| Verified grant | With a backstage operator, wait for their confirmation that Okta has the Finance group, then sign out and sign in again as the same employee. Open the report. With one presenter and no backstage operator, use a previously verified Finance example and identify it as a different synthetic employee. | “This is the result once the approved Finance grant has reached the portal.” |
| Mover | Show a prepared transfer example. The employee home page opens, and **Open report** is denied. | “Moving out of Finance removes Finance access and preserves the employee's normal access.” |
| Leaver | Show a prepared leaver in a fresh browser session. Launch the portal and show that the employee can no longer sign in. | “Once the departure is effective and processed, the employee loses access.” |

For a live same-employee approval demo, the backstage IAM operator runs the existing Okta provisioning step **after** the role owner approves. They verify the target group before the presenter signs in again. For a solo demo, rehearse and capture the before-and-after screens in advance if you want to show the same employee throughout. Label prepared evidence as a rehearsal result. A midPoint approval proves the governance decision. The portal screen proves that the decision reached the app.

## Engineer rehearsal

1. Start the [local stack](local-installation.md), check [the Okta provisioning configuration](okta-provisioning.md), and start the [employee portal](employee-portal.md). Verify direct sign-in and the dashboard tile from the workstation hosting the lab.
2. Prepare synthetic identities for four states. Keep the Finance role owner on a separate browser profile.

   | Identity state | Rehearsal check |
   | --- | --- |
   | Pending Finance joiner | Okta account is active. The employee has Workforce Baseline and can sign in. The Finance owner has an open work item. The report is denied. |
   | Approved Finance example | The approval case has closed, the employee has the Finance group in Okta, and a fresh portal sign-in opens the report. |
   | Mover | After the [Finance transfer](mover.md) is verified, a fresh sign-in opens the portal and the report is denied. |
   | Leaver | After [revocation](leaver.md), a fresh sign-in fails. Use a fresh browser session because an existing portal session can remain usable until it expires. |

3. Rehearse the midPoint approval with a separate throwaway request. Leave the live demo request pending. Prepare the browser profiles and screenshots using synthetic data.
4. For a live handoff, the backstage engineer uses the employee's OrangeHRM internal number, previews the Okta change, applies it, and confirms the result in Okta. [Provisioning command and expected output](okta-provisioning.md#run-the-joiner-demo)

## Operating the integration

HR and the access owner use their application screens. Integration code reads the source, applies the permitted downstream change, and records the result. In an operational deployment, schedule that code or run it as a worker so engineers can review exceptions and retry failed operations.

| Lifecycle step | NovaBank today | Acceptance check for unattended operation |
| --- | --- | --- |
| HR intake and Finance request creation | HR intake can run on a schedule. Finance request creation has a separate command that can be scheduled. | An HR change creates one correlated identity or one eligible approval case. |
| Finance approval | The Finance owner acts in midPoint. | An approved case records the owner decision and persists the new assignment. |
| Okta apply after approval | An operator previews and applies the change on demand. | An unattended run verifies the group addition and reports failures for retry. |
| Mover and leaver | An operator runs the relevant command after the effective HR change. | An unattended run recognizes the change, applies verified removals, and reports incomplete revocations. |

MidPoint offers native resource mappings and synchronization when compatible resources are configured. A background worker can also run the existing bridge for integrations that need custom API handling. Either path should keep privileged credentials server-side, record outcomes, and show an incomplete operation as pending or failed until the target is verified. For the live demo, the acceptance test is a sequence of browser actions from HR change or approval to verified employee access, with no terminal on the shared screen. [midPoint resource configuration](https://docs.evolveum.com/midpoint/reference/support-4.10/admin-gui/resource-wizard/) · [midPoint synchronization tasks](https://docs.evolveum.com/midpoint/reference/support-4.10/tasks/synchronization-tasks/)
