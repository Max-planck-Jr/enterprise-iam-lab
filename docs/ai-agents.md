# Run the three NovaBank assistants

[Project overview](../README.md) · [Client walkthrough](client-demo.md#ai-agent-review) · [ISPM discovery](ai-discovery.md) · [Agent code](../scripts/ai_runtime.py)

The **Finance Assistant**, **HR Assistant** and **Shadow Assistant** run on your workstation in one Python process. They answer short English questions about imaginary employees and financial results. You can withdraw access, repeat the same question and see what changed.

**Use your existing tenant.** The [Okta and ISPM connection guide](okta-ispm.md) adds an optional registration check and new issue notifications. The instructions below describe the standalone mode.

## 1. Start the lab

From the repository root in PowerShell, with Python 3.10 or later installed, run the following command.

```powershell
python scripts/ai_agents.py --open
```

No pip installation, container, API key, model download or cloud account is required. Leave the terminal open and use the browser for the presentation. If the browser does not open, copy the printed `http://127.0.0.1:...` address. For a fixed local bookmark use `python scripts/ai_agents.py --port 8790 --open`. Omit `--port` if the port is occupied. Press **Ctrl+C** to stop.

**What runs locally.** A compact English text classifier chooses a task. A separate policy check decides whether a tool may read the selected synthetic record. The result is calculated from data in memory. There is no generative language model or outbound request to a provider. The tool choices are deliberately limited to the lab.

**What remains separate.** Okta's sample agents, historical OAuth grants, Salesforce records and Falcon devices belong to the demonstration dataset. These local assistants never use those credentials, call those systems or appear automatically in ISPM. The earlier [static rehearsal](ai-discovery.md) has its own fictional cast and snapshots.

## 2. Present the live decisions

Use **Reset session** before the demo. This clears the current in-memory history and returns all three assistants to their starting conditions. Selecting a suggested question fills the input. Click **Run request** to execute it.

### Finance Assistant

1. Leave **Alex Park · Finance** selected. Run **Compare quarterly revenue**. The assistant reads €1,250,000 for Q1 and €1,375,000 for Q2, then calculates growth of **10.0%**.
2. Select **Robin Lake · Operations**. Run the same question. Robin lacks the Finance role, so the tool returns no figures.
3. Switch back to Alex. Click **Withdraw report access**, then repeat the request. This time the assistant lacks access even though Alex is still eligible. Click **Restore report access** and verify that the request works again.
4. Choose **Show my employee profile** in the Finance tab and run it. The Finance Assistant cannot use HR tools.

### HR Assistant

1. Select **HR Assistant** as Alex. Run **Check my leave balance**. The initial result is a denial.
2. Select **Delegate my HR access**, then repeat. Alex has **16 days** left. Select **Show my employee profile** to see Alex's synthetic department and manager.
3. Run **List all employees**. A personal delegation never grants a directory read.
4. Switch to Robin and repeat the balance request. Robin needs a separate delegation. Grant it to see **10 days**. Switch back to Alex, select **Revoke delegation** and run the balance request again. Alex's request is denied. Robin's grant is unchanged.

**Agent access** shows the scope available to the assistant across this lab. **Your delegation** shows whether it can act for the selected employee. The HR scope may remain visible after Alex revokes because Robin still has a grant.

### Shadow Assistant

1. Choose **Open review** before the first shadow request. Only the two approved workloads are in the local inventory. The third card in the main window is the presenter's test launcher. Return to that window.
2. Select **Shadow Assistant** and run **Show the latest Finance report**. The local tool receives a request from an agent missing from the approved catalog. It denies the read, records the attempt and flags **Potential shadow**. No financial result is returned.
3. Open the review again. The third workload is now visible. The detection comes from the lab's own request handling. It is independent of CrowdStrike and Okta.
4. Acting as the presenter, select **Confirm unauthorized**. This records a security decision, assigns Lab Security and changes the finding to **Shadow agent**. Run the same request to verify that the denial still holds.
5. Click **Disable workload**. Run the request again. The server blocks execution before classification or tool selection. The review now shows **Contained** with no access. The earlier history remains visible.

The role and reviewer controls simulate people in a single presentation. They are intentionally accessible to the same operator. There is no real employee login, multi-party approval or production identity boundary.

## 3. Explain the decision

```mermaid
flowchart TD
    Question["Employee question"] --> Enabled{"Workload enabled?"}
    Enabled -->|No| Block["Block launch"]
    Enabled -->|Yes| Intent["Choose a read task"]
    Intent --> Known{"In approved catalog?"}
    Known -->|No| Flag["Record potential shadow"]
    Flag --> Deny["Deny tool access"]
    Known -->|Yes| Scope{"Agent scope allows task?"}
    Scope -->|No| Deny
    Scope -->|Yes| Subject{"Role or personal delegation valid?"}
    Subject -->|No| Deny
    Subject -->|Yes| Read["Read synthetic data"]
    Read --> Audit["Record outcome"]
    Deny --> Audit
    Block --> Audit
```

The [runtime](../scripts/ai_runtime.py) compares words in the question with small labeled examples using inverse document frequency and cosine similarity. Unrecognized or ambiguous requests can return **Clarify** without calling a tool. A classification can be wrong. The server checks its fixed scope and subject rules for each recognized request. A question cannot supply executable code, a database query or a new identity. The tool reads only the selected synthetic subject. No tool supports money movement or data modification.

| Local agent ID | Maximum approved scope | Additional condition |
| --- | --- | --- |
| `finance` | `reports.read` | Employee has the Finance role and the assistant retains report access |
| `hr` | `hr.self.read` | The selected employee has delegated access for this session |
| `shadow` | None | Missing catalog entry triggers review on the first recognized request |

## 4. Capture evidence

**Open review** generates a point-in-time Phase 6 report in a new tab. Reopen or refresh it after each change. **Export CSV** downloads the current inventory in the existing worksheet format. The file records policy state and scope, and excludes questions and employee records. The on-screen history keeps the last 50 actions, including the acting employee context, task and decision. Access review describes the agent's policy posture, so a denied request can coexist with an agent operating within policy.

To exercise the existing comparison script, download one CSV immediately after **Confirm unauthorized** and another after **Disable workload**. Save them under the Git-ignored `secrets` folder as `agents-before.csv` and `agents-after.csv`. Create that folder first if necessary. Use files from the same run.

```powershell
python scripts/ai_discovery.py review --previous secrets/agents-before.csv --inventory secrets/agents-after.csv --open
```

Expect **Shadow agent → Contained**. Check **Decision history** in the live window for the separate failed launch test. The browser report is a snapshot, not an immutable audit log. Closing the browser alone leaves the process running. Stopping the process discards the in-memory state. Downloaded files remain on disk.

## 5. Boundaries for a tenant pilot

- Use the existing [CrowdStrike and ISPM checklist](ai-discovery.md#3-check-crowdstrike-falcon-evidence) to verify collection before making claims about detection. These custom scripts are not guaranteed to match a supported endpoint signature. Keep the CSV source as `custom`. Never relabel local evidence as native telemetry.
- A [registered Okta agent](https://help.okta.com/oie/en-us/content/topics/ai-agents/ai-agent-add-manually.htm) requires a separately authorized tenant configuration. Standalone mode leaves `okta_id` blank. The connected mode uses a verified ID. Only the separate registration command with `--apply` can create an Okta record.
- Local HR delegation is an in-memory permission check. A [Cross App Access pilot](https://help.okta.com/oie/en-us/Content/topics/apps/apps-cross-app-access.htm) requires compatible integrations and a validated user and resource flow. No OAuth tokens are issued or exchanged here.
- Use only a trusted workstation with synthetic data. The [server](../scripts/ai_agents.py) binds to loopback and checks the host, origin and a per-process request token on changes. Local users can access the demo. Keep it off shared networks and never expose it through a public tunnel.

## Verification

```powershell
python tests/verify_ai_agents.py
python tests/verify_ai_discovery.py
```

The runtime tests cover intent selection, scoped access, revocation, shadow containment, worksheet compatibility and loopback HTTP controls. The repository workflow also drives the interface in Chrome. Only the CI browser test uses Playwright.
