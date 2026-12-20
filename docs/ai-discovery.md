# Phase 6 | Discover AI agents and investigate shadow AI

[Roadmap](roadmap.md) · [Architecture](architecture.md) · [Client walkthrough](client-demo.md#ai-agent-review) · [Review script](../scripts/ai_discovery.py)

**Start here for a presentation.** From the repository root in PowerShell, run this once before the meeting. Python 3.10+ is sufficient. No VM, Docker stack, LLM subscription or tenant credentials are needed.

```powershell
python scripts/ai_discovery.py demo --open
```

If the browser stays closed, open `secrets\ai-demo.html`. Select a row to see the owner, evidence, current access and approved permissions. Switch between **Initial review** and **After remediation**. The report uses [synthetic observations](../infrastructure/ispm/before.csv) and a [simulated recheck](../infrastructure/ispm/after.csv). The three agents are examples, not running workloads. They never appear automatically in Okta.

| Initial evidence | What to demonstrate | Expected recheck |
| --- | --- | --- |
| Finance Briefing | Finance approved read access to reports | Within policy |
| Payment Assistant | The approved agent can also write payments | Only invoice reading remains |
| Local Research Bot | Security documented a denial and the bot is active | Endpoint Security took ownership, disabled it and verified zero remaining rights |
| Notes Assistant | A browser consent granted mail and offline access | Still open pending review |
| Local Files Server | An MCP server exposes file access | Its operator verified containment |

The first view has three agent records, one confirmed shadow agent and four open inventory findings. The recheck keeps three agent records, with one finding still open. The same three Fortinet events appear in both views as historical context. The unlinked Okta registration is a separate mapping task. Neither contributes to the inventory finding count.

## 1. Find the sources in your tenant

1. Open your existing **Okta Identity Security Posture Management** console from your organization's assigned launch link. Check that the selected organization is the lab. Use an account authorized to view the inventory. The NovaBank Employee Portal and the Okta API Services application are separate from this console.
2. Open **Settings → Sources Gallery**. Some guides use **Integration gallery**. Inspect configured instances, status, last successful collection, permissions and the scope of included assets. A gallery tile alone does not establish that a source is collecting data.
3. Look for **Fortinet**, **FortiGate**, **FortiAnalyzer** or **FortiSASE**. Record the exact label and whether the record identifies a workload or an application event. If Fortinet is visible only in another security console, use [the file path below](#3-check-fortinet-evidence). If you see **CrowdStrike Falcon**, that is a different product. Leave existing integrations intact.
4. Open **Inventory → AI agents**. Check the available views below. Older consoles may use **Discovered agents** for builder records. Inspect a detail panel and the source identifier before counting an agent. If the menu is missing, verify your console, tenant, role and feature availability with the lab administrator.
5. For each channel, record the collection window in UTC, included devices or tenants, exclusions, latest successful refresh and a known test case. Use the same boundaries at reassessment. Keep any gaps visible to the presenter.

[Okta discovery methods and entitlements](https://help.okta.com/ispm/en-us/content/topics/ispm/ai-agent-overview.htm) · [Managed app inventory](https://help.okta.com/oie/en-us/content/topics/ai-agents/ai-agents-identify-managed-apps.htm)

## 2. Validate each discovery path

| Source and console view | Pilot check and expected evidence | Scope boundary |
| --- | --- | --- |
| Managed platforms → **Builder platform agents** | Start with an existing [Salesforce Agentforce integration](https://help.okta.com/ispm/en-us/content/topics/ispm/salesforce.htm). In a sandbox, identify a test agent with access only to synthetic reports. After collection, match the platform ID and inspect owner, resources and permissions. | Check each connected instance separately. Copilot Studio and Bedrock depend on the tenant catalog. No Entra setup in this phase. |
| Managed Chrome → **Browser OAuth grants** | Have the browser administrator check the [Secure Access Monitor deployment](https://help.okta.com/ispm/en-us/content/topics/ispm/configure-sam-plugin.htm) for a pilot profile, including certificate and extension policy. Use an existing [AI-tagged grant](https://help.okta.com/ispm/en-us/content/topics/ispm/shadow-ai-apps.htm) or an approved low-privilege test consent with a synthetic account. Check client, resource, consenting user, time and scopes. | An OAuth grant can expose data even when no agent was registered. Visits, unmanaged profiles, prior consents and API-key use require separate evidence. Never relax consent restrictions for this demo. |
| Endpoint → **Endpoint agents** | If [CrowdStrike Falcon](https://help.okta.com/ispm/en-us/content/topics/ispm/connect-crowdstrike-falcon.htm) is connected, check the covered lab device, supported application and collection time. Open the agent and match its device and user. | Availability depends on licensed telemetry and connector permissions. If unavailable, keep the gap and use a validated alternative inventory. |
| Tool access → **MCP servers** | With Falcon Insight coverage, pivot from a supported endpoint agent to its Model Context Protocol server and review activity. Confirm exposed tools, credentials and data boundaries with the operator. | Falcon Discover alone does not establish MCP coverage. A server may serve several agents. Never count the server as an agent. |
| Network, secure web gateway or CASB | Review Fortinet GenAI signatures, including MCP or Agent2Agent (A2A) where supported. Trace the time, device and principal to independent workload evidence. | A browser user can cause the same event. Off-network devices, local models and unclassified encrypted flows may be invisible. |
| Custom, embedded, cloud or unattended workload | Reconcile approved service inventories, cloud runtimes, deployment records, model gateway usage, OAuth clients, machine accounts and key metadata with the service owner. Use `custom` only after verifying an actual agent. | These are supplemental operator checks. A repository, a service account, a key or a model call alone goes into `signal`. Never import key material. |
| Okta agent registry | If enabled, compare agent IDs with [the read-only registry check](#5-optional-okta-registration-check). Investigate unlinked registrations and missing mappings. | Registration, operation and business approval are three separate facts. |

A tool used outside the approved process is shadow AI. For this lab, a **confirmed shadow agent** requires an identified active agent and an explicit denial from the responsible reviewer. An agent awaiting validation is a **potential shadow**. Keep AI application use, browser grants and tool activity visible even if no agent can be attributed. No single connector gives complete visibility.

## 3. Check Fortinet evidence

Start with the exact source identified in step 1. Use the existing configuration. Do not enable traffic inspection or send sample prompts to a public service for this exercise.

1. In the Fortinet console, use application-control events for a short authorized lab window. If an analyst supplies the data, ask for a reduced export with `appcat`, `app` and `action` only. Retain the event reference and collection window in the private investigation record.
2. Create the private workspace if needed. Save the export as `secrets\fortinet.csv` in UTF-8. A FortiOS text export with one `key=value` event per line can instead use `secrets\fortinet.log`. Use the matching filename in the command.
3. If the data comes from FortiSASE or a custom integration, verify how its fields map before renaming them. If only a finding is available, record it as `signal` in the inventory. Do not convert a dashboard total into individual agent records.

```powershell
New-Item -ItemType Directory -Force -Path .\secrets | Out-Null
```

```csv
appcat,app,action
GenAI,OpenAI.ChatGPT_Post,pass
GenAI,Protocol.MCP.Tools,block
```

```powershell
python scripts/ai_discovery.py review --fortinet secrets/fortinet.csv --open
```

The example produces one allowed and one blocked event with **zero agent records**. The parser groups events by signature and outcome. It accepts the exact `GenAI` category, counts skipped lines and keeps unfamiliar actions as unknown. Each matching line counts once. Use a single export to avoid double counting. Check unrecognized classifications and version-specific action names before drawing conclusions. A pass records the network control's decision, not a successful data transfer.

[FortiOS GenAI application logs](https://docs.fortinet.com/document/fortigate/7.6.4/administration-guide/679448/protecting-genai-access-using-application-control) · [FortiOS MCP and A2A examples](https://docs.fortinet.com/document/fortigate/8.0.0/new-features/845410/agentic-ai-protocol-support-in-fortios)

## 4. Review ISPM evidence locally

ISPM and its configured integrations perform discovery. The local report reads a **normalized operator worksheet**. It does not poll the ISPM console or assume an export format. Use a supported export where available or transcribe a small authorized sample from the inventory. Start with the header only.

```powershell
New-Item -ItemType Directory -Force -Path .\secrets | Out-Null
if (-not (Test-Path .\secrets\current.csv)) { Copy-Item .\infrastructure\ispm\inventory-template.csv .\secrets\current.csv }
```

Fill `current.csv` with one observation per source record. Use aliases for devices and teams. Use UTF-8, comma separators and the original header order. In a French Windows locale check that the CSV editor did not change the separator. Store identifiers as text.

| Fields | Meaning |
| --- | --- |
| `source` | `builder`, `endpoint` and `custom` identify agents. `oauth`, `mcp` and `signal` represent other evidence. |
| `instance`, `record_id` | Stable source instance and record key. For endpoints, include the device in the instance key. The tuple with `source` must be unique and consistent across checks. Never join on name or email. |
| `label`, `observed_at`, `state` | Sanitized display label, source observation time such as `2026-01-05T10:00:00Z` and `active`, `disabled` or `unknown`. Use the time of the source check. |
| `owner`, `decision` | Accountable team or blank. Record `pending` until a reviewer explicitly says `approved` or `denied`. Keep the actual authorization record outside Git. |
| `access`, `allowed` | Effective permissions and separately approved permissions. Use exact case-sensitive names separated by a vertical bar, `?` for unknown, `-` for verified none. Expand inherited permissions at source. The tool compares literal values and does not resolve permission hierarchies. |
| `evidence`, `okta_id` | Unique reference to a private observation, then optionally its verified Okta agent registration ID. Leave the final field empty for other evidence. Keys and references use letters, digits, dot, underscore, colon or hyphen. |

```powershell
python scripts/ai_discovery.py review --inventory secrets/current.csv --open
```

Add `--fortinet secrets/fortinet.csv` when ready. Each review replaces `secrets\ai-review.html`. Check the generated time and source observation dates. Following a failed run, discard the previous output. Record counts describe supplied evidence only. A missing source, an empty export or a stale connector cannot certify the absence of shadow AI.

**Data handling.** Keep exports, configuration, reports and private keys under the Git-ignored `secrets` directory with restricted local access. The HTML embeds labels, references, registration IDs and access details. Keep prompts, message content, personal addresses, URLs with query strings and credentials out of the worksheet. Present only the synthetic report publicly. Delete private working copies according to the agreed retention policy.

## 5. Optional Okta registration check

Only proceed if **Okta for AI Agents** and its registry API are available. ISPM discovery can run independently. This step queries the [Okta v2 list of registered agents](https://developer.okta.com/docs/api/secures-ai/openapi/secures-ai-workload-principals/secures-ai-workload-principals/agentregistrationv2/listaiagentsv2). It cannot enumerate unregistered shadow agents.

1. Follow the [API Services setup](okta-provisioning.md#one-time-setup) using a **separate** lab service app and its own key pair. Grant just `okta.aiAgents.read` for this task and use the minimum supported admin role for that API. Verify the app has no automatic super-admin assignment. Skip this check if the required role is inappropriate. The portal OIDC client, group IDs and workforce write scopes are unnecessary.
2. Save the following as `secrets\ai-okta.json` with the correct org origin, service client ID, registered public key ID and matching private PEM filename. Keep the PEM beside the JSON. Never upload the private key.

```json
{
  "okta_org": "https://your-demo-org.okta.com",
  "client_id": "REPLACE_WITH_REGISTRY_CLIENT_ID",
  "key_id": "REPLACE_WITH_PUBLIC_KEY_ID",
  "private_key_file": "ai-reader.pem"
}
```

3. Run this from the project's Python environment. The existing token helper handles signing and DPoP challenges in memory. An encrypted PEM may prompt for its passphrase.

```powershell
python -m pip install -r requirements-okta.txt
python scripts/ai_discovery.py review --okta secrets/ai-okta.json --inventory secrets/current.csv --open
```

The registry check can run alone by omitting `--inventory secrets/current.csv`. **Needs mapping** means no worksheet row linked that ID. **ID absent** means the supplied ID was missing in the returned roster. Check the org and permissions. A 403 warrants a scope, role and entitlement check. A 404 warrants a tenant and API availability check. Keep using the worksheet if the registry is unavailable.

## 6. Remediate and verify

1. Preserve `current.csv` as `before.csv` under `secrets`. Have the business owner confirm the purpose, required data, least privilege and expiry. Security reviews unresolved ownership, cross-department access and conflicting Finance capabilities. Keep a separate reviewer for privileged decisions.
2. In the authorized sandbox, use the platform's controls to remove excess rights or disable the disallowed agent. Revoke related grants and sessions where applicable. Review service credentials with their owner before rotation, especially if shared. Recheck the underlying resource even after changing the registration. The script never performs these writes.
3. After the next successful collection, independently verify access against synthetic data. Confirm an approved read still works and the withdrawn operation is denied. Record the result in a new private evidence reference with a later timestamp. Fill a fresh `current.csv` with the same stable keys. If a record disappeared, leave it absent until you have independent source evidence.
4. Compare the snapshots. A missing row stays unresolved. Reused evidence, a changed approval or a still-active linked registration can require further review. A contained denied identity must be disabled, owned and verified to have no access.

```powershell
python scripts/ai_discovery.py review --previous secrets/before.csv --inventory secrets/current.csv --open
```

**Tenant acceptance** requires a source-confirmed workload, an accountable owner, a documented access decision, a real control change and an independently verified recheck. Keep the source ID, timeline and test outcome in the ticket. An offline run alone does not complete tenant acceptance.

**Delegation gate.** If the tenant supports [Cross App Access](https://help.okta.com/oie/en-us/Content/topics/apps/apps-cross-app-access.htm), plan a separate agent-to-resource pilot with a registered agent, a test employee and a compatible resource. Verify that only the approved user and agent combination can read the synthetic report. Repeat with an unentitled user and after withdrawal. The current lab does not exchange delegated tokens, change midPoint roles or push events to Wazuh. Microsoft Entra ID remains the final integration.

## Offline verification

```powershell
python tests/verify_ai_discovery.py
python scripts/ai_discovery.py demo
node tests/verify_ai_report.cjs
```

Node is needed only for the optional display logic test. The tests use fixtures and mocked registry responses. No tenant credentials are used.
