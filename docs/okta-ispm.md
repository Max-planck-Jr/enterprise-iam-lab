# Connect NovaBank to the existing Okta org and ISPM

[Run the assistants](ai-agents.md) · [ISPM discovery](ai-discovery.md) · [Architecture](architecture.md) · [Roadmap](roadmap.md)

Use the same Workforce org that already provisions NovaBank employees. Keep its existing ISPM source and SSO configuration. This guide adds two independent connections. Enable either one or both.

| Connection | Live operation | Evidence that it works |
| --- | --- | --- |
| Okta for AI Agents | Verify the Finance and HR registrations before each recognized tool request | A linked agent passes the registry check only when its current Okta status is `ACTIVE`. Local authorization still applies. |
| Okta ISPM | Receive new issue notifications through an authenticated webhook | An authorized delivery appears in the browser. Confirm a new in-scope finding against the actual ISPM console. |

The employee switcher and HR delegation are synthetic. The API reader authenticates itself to Okta. This is a registry status check, not an agent signing in, a user token exchange or Cross App Access. Neither connection publishes Python processes into **ISPM → AI Agents**. Okta documents [supported discovery sources](https://help.okta.com/ispm/en-us/content/topics/ispm/ai-agent-overview.htm) separately. Keep Shadow Assistant out of the registry. Never attach the sample Lead Qualifier ID to a NovaBank agent.

```mermaid
flowchart TD
    Lab["NovaBank assistant"] --> Gate{"Approved local workload?"}
    Gate -->|No| Review["Deny and review locally"]
    Gate -->|Yes| ID["Verify agent ID in Okta"]
    ID -->|Active| Policy["Check local role or delegation"]
    ID -->|Other or unreachable| Deny["Deny tool access"]
    Policy -->|Allowed| Tool["Synthetic Finance or HR tool"]
    Policy -->|Denied| Deny
    Workforce["Existing Okta org"] -->|"Existing source"| ISPM["ISPM"]
    Workforce -->|"Registry response"| ID
    ISPM -->|"New issues via HTTPS"| Hook["Isolated receiver"]
    Hook -->|"Redacted summary"| UI["Presenter view"]
    Review --> UI
    Tool --> UI
    Deny --> UI
```

## 1. Check the existing tenant

On the Windows workstation where provisioning works, open PowerShell in the repository root. Do not copy the secrets folder to GitHub. Verify the hostname and avoid creating a second connector.

```powershell
(Get-Content -Raw .\secrets\okta.json | ConvertFrom-Json).okta_org
```

In the ISPM console, locate the existing Okta instance under **Settings → Integration gallery** or **Sources Gallery**. Confirm that the domain matches, check the last successful collection and verify the lab scope. Signing in to ISPM and collecting data from Workforce are distinct functions. See the [Okta source guide](https://help.okta.com/ispm/en-us/content/topics/ispm/okta.htm). The optional [Workload identities inventory](https://help.okta.com/ispm/en-us/content/topics/ispm/workload-identities-inventory.htm) may list service applications. A listed application is not proof of AI agent discovery.

### Check the registry

```powershell
python -m pip install -r requirements-okta.txt
python scripts/ai_okta.py check
```

The check reads `secrets/okta.json` and uses its `okta_org` as the tenant boundary. It prefers a dedicated reader in `secrets/ai-okta.json` when available and otherwise requests only `okta.aiAgents.read` with the existing service client. A normal provisioning client may lack this grant. The existing PEM signing and DPoP code handles token acquisition. Do not paste a token into PowerShell or give a private key to the browser.

For a dedicated reader, use the [API Services setup](okta-provisioning.md#one-time-setup) in the **same org**, with a separate key pair. Save the four fields from [the reader configuration](ai-discovery.md#5-optional-okta-registration-check). Use the documented AI Agent Admin role where permitted and grant `okta.aiAgents.read`. Do not add Super Admin or grant write scopes to the presenter. A different org is rejected before a token request.

| Output | Meaning |
| --- | --- |
| `REGISTRY_READ_OK` | The registered-agent API returned a valid inventory. This says nothing about ISPM delivery. |
| `UNLINKED` | No verified local mapping. Register or link the intended agent. |
| `VERIFY_ID` | A matching display name exists. Inspect it in Okta and link the exact agent ID. |
| `STAGED`, `INACTIVE` | The record exists. Tool access remains blocked. |
| `ACTIVE` | The registration passes the first check. Local authorization can still deny the request. |
| `UNAVAILABLE` | A runtime check failed. The read is blocked. Check connectivity, credentials and org permissions. |
| HTTP 403, 404 or `invalid_scope` | Confirm the org, product entitlement, role, scope and v2 API availability. An ISPM subscription alone does not establish access to this registry. The issue receiver can operate independently. |

### Resolve HTTP 400 consent_required during check

If the failing call is `POST /oauth2/v1/token`, Okta has not issued the reader token. The check stops before requesting the inventory. Keep the Workforce org URL. The ISPM console, portal OIDC client, registrar and webhook are separate.

1. Look at `READER_CONFIG` and the last six characters of the client ID in the error. To verify the **full Client ID** privately on Windows, run the following in the project root. Only the ID is displayed.

   ```powershell
   $readerFile = if (Test-Path .\secrets\ai-okta.json) { '.\secrets\ai-okta.json' } else { '.\secrets\okta.json' }
   (Get-Content -Raw $readerFile | ConvertFrom-Json).client_id
   ```

2. In the Workforce **Admin Console → Applications → Applications** (or **Applications and Resources → Applications**), open the intended **API Services** app and compare **General → Client ID**. If the check selected the provisioning app and you want to keep privileges separate, configure the dedicated reader above and verify its ID first.
3. Have a Super Admin open the matching app's **Okta API Scopes** tab. Find `okta.aiAgents.read` and click **Grant** if missing. The administrator grants consent. The client itself does not need Super Admin. The check requires no `okta.aiAgents.manage` grant.
4. Repeat `python scripts/ai_okta.py check`. Look for `REGISTRY_READ_OK`. If the scope is unavailable, confirm access to the agent registry in this org. If already granted, verify the client ID, org and failed token event under **Reports → System Log** using the request ID and time. Never share private keys or tokens.
5. A subsequent **GET** error at the registry is a different stage. For HTTP 403, verify the service app's **Admin Roles** assignment and that the org supports this API. Check the [service app grants guide](https://developer.okta.com/docs/guides/implement-oauth-for-okta-serviceapp/main/#grant-allowed-scopes) and [list-agent permissions](https://developer.okta.com/docs/api/secures-ai/openapi/secures-ai-workload-principals/secures-ai-workload-principals/agentregistrationv2/listaiagentsv2).

## 2. Link one approved agent first

Start with Finance. Use **Directory → AI Agents → Register AI agent → Register manually** in the Workforce Admin Console if your org allows custom agents. Follow [Okta's registration guide](https://help.okta.com/oie/en-us/content/topics/ai-agents/ai-agent-add-manually.htm). Choose the homegrown custom option, use the exact name **NovaBank Finance Assistant**, and assign accountable lab owners. Leave unrelated resource access unassigned. Do not use the provisioning client ID, the portal client ID or a sample agent ID as the agent ID.

Identify the registered agent's ID in its details. Enter it when prompted. The script reads the record from Okta and verifies its ID and expected name. The link command only writes a private local mapping.

```powershell
$financeId = Read-Host 'Okta agent ID for NovaBank Finance Assistant'
python scripts/ai_okta.py link finance $financeId
python scripts/ai_okta.py check
python scripts/ai_agents.py --okta --open
```

A linked staged agent provides a useful denial test. Complete the credential, ownership and activation requirements in Okta only for a separately authorized lab agent. Activation is an administrator action. Once active, choose **Alex Park → Finance Assistant → Run request**. Repeat as Robin to demonstrate the additional role check. A status change in Okta affects the next verified request. There is no positive status cache. A connection failure cannot switch the process to offline mode.

Repeat for **NovaBank HR Assistant** using `python scripts/ai_okta.py link hr $hrId` with the verified HR agent ID. Restart after adding a new binding. HR access still requires the selected employee's local delegation. With only Finance linked, HR stays blocked in this mode.

### Optional scripted registration

If you prefer the console route above, skip this subsection. Previewing requires only the reader. Applying requires a separate `secrets/ai-registrar.json` with the same four fields as the reader, its own service client and key, the same org, `okta.aiAgents.manage` and an appropriate admin role. Limit its availability to the setup period.

```powershell
python scripts/ai_okta.py stage finance
```

After checking the displayed org and `WOULD_STAGE`, the following command creates one real registration and verifies it by ID. It does not activate the agent, bind credentials or grant access to data.

```powershell
python scripts/ai_okta.py stage finance --apply
```

Use `hr` for the second agent. The program refuses to adopt a name match. The `agent-finance.json` and `agent-hr.json` files are bound to the exact org and ID. A `.pending` file protects an ambiguous create from automatic replay. If a timeout occurs, inspect the directory first. If the record exists, use `link`. Only after independently confirming there is no remote registration should an administrator clear the corresponding pending marker and retry. Removing a local file does not delete a registration in Okta.

[Register](https://developer.okta.com/docs/api/secures-ai/openapi/secures-ai-workload-principals/secures-ai-workload-principals/agentregistrationv2/registeraiagentv2) · [Retrieve by ID](https://developer.okta.com/docs/api/secures-ai/openapi/secures-ai-workload-principals/secures-ai-workload-principals/agentregistrationv2/getaiagentv2) · [List registrations](https://developer.okta.com/docs/api/secures-ai/openapi/secures-ai-workload-principals/secures-ai-workload-principals/agentregistrationv2/listaiagentsv2)

## 3. Receive real ISPM issues

This connection works even when the registry feature is unavailable. Use the existing `secrets/okta.json` configuration to identify the Workforce source. The receiver alone makes no Okta management API requests.

```powershell
python scripts/ai_agents.py --ispm --open
```

1. The process opens the normal local presenter window and a separate receiver on `127.0.0.1:8791/hooks/ispm`. It creates `secrets/ispm-hook.key` on first launch. Keep the key private. **Receiver ready** only means a listener has started.
2. Use an approved HTTPS gateway reachable from the ISPM service. Forward only authenticated `POST /hooks/ispm` traffic to the loopback receiver on the same host. Preserve the authentication header and JSON content type. Use a valid TLS certificate, request limits and rate limiting. Exclude payloads and secret headers from logs. Keep the presenter port, `/`, `/state`, `/act` and exports private. An Okta cloud service cannot call your workstation's localhost URL directly. Without suitable HTTPS ingress, skip outbound configuration and leave delivery unverified.
3. In ISPM go to **Settings → Outbound integrations → Webhook**. Inspect any existing destination before making changes. Do not replace an active integration. Use a dedicated approved lab destination or a route on your existing event gateway. Set the public HTTPS address ending in `/hooks/ispm`. Select **HTTP Headers** and use `X-NovaBank-ISPM` as the key name. Paste the value of `secrets/ispm-hook.key` into the private value field. Do not put it in a URL or screenshot.
4. Select **Test connection**. In the local window click **Refresh issues**. A valid delivery changes the receipt message. The sample account may be filtered because its source differs from your org. This tests transport only.
5. For the approved lab route, use **Automate webhook** to enable notifications for selected issues. ISPM sends new detections. Historical sample grants and running a local assistant do not trigger a replay. Verify one new in-scope event by matching the delivery time, category of entity and severity with ISPM. Do not cause a security incident to generate a test.
6. Once both paths are ready, stop the first process with **Ctrl+C** and run the combined command.

```powershell
python scripts/ai_agents.py --okta --ispm --open
```

**Privacy and correlation.** The receiver accepts authenticated `issue.created` messages with source `Okta ISPM`. The last 50 distinct supported event IDs and redacted summaries are kept in process memory. An Okta account event is accepted for the exact configured source hostname. It links only on a matching service identifier and a saved local binding. OAuth grant events have a separate identifier namespace and remain marked unlinked with unverified source. Restrict the sending integration to the lab. Other entity types do not appear in the report. No notification changes permissions or disables an agent. The protected header proves possession of a shared secret, not an independent signature from Okta.

**Reset session** clears the local exercise while retaining the receiver and registry checks. Restarting clears incoming events. To stop the pilot, disable only the lab automation, remove the gateway route and stop the process. Retire temporary credentials in the appropriate console. Retain the original Workforce integration.

[ISPM outbound webhook configuration](https://help.okta.com/ispm/en-us/content/topics/ispm/config-event-hook.htm) · [Event payload reference](https://help.okta.com/ispm/en-us/content/topics/ispm/hook-reference.htm)

## 4. Verify without tenant changes

```powershell
python tests/verify_ai_integration.py
```

These tests use simulated registry responses and real loopback requests. A passing test run does not verify tenant entitlements, discovery, agent authentication, XAA or a delivery from your ISPM instance. Record the registry check and ISPM receipt separately when demonstrating the live tenant.
