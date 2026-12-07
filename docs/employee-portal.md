# Employee portal with Okta sign-in

[Project overview](../README.md) · [Okta provisioning](okta-provisioning.md) · [Workforce lifecycle](workforce-lifecycle.md)

The local NovaBank portal signs users in through Okta. Okta assigns the portal to the workforce group. The portal also checks the groups in the verified OIDC ID token and enforces the Finance entitlement on the report route.

```mermaid
flowchart TD
    O["Okta OIDC sign-in"] --> T["Verify ID token"]
    T --> B{"Workforce Baseline?"}
    B -->|No| D["Deny portal access"]
    B -->|Yes| P["Open employee portal"]
    P --> F{"Finance Reporting?"}
    F -->|No| E["Deny report access"]
    F -->|Yes| R["Show sample report"]
```

| Okta groups in the ID token | Employee portal | Finance report |
| --- | --- | --- |
| Workforce Baseline | Open | HTTP 403 |
| Workforce Baseline and Finance Reporting | Open | Open |
| Workforce Baseline absent | Denied | Denied |

## Configure the Okta web app

1. In the Okta Admin Console, create an **OIDC Web Application** named **NovaBank Employee Portal**. Enable **Authorization Code**, choose **Client secret** authentication, and register this exact sign-in redirect URI.

   ```text
   http://localhost:8082/oidc/callback
   ```

   The portal uses Okta's org authorization server, requests `openid profile groups`, and sends an S256 PKCE challenge. Use a separate web app for employee sign-in so the API Services client stays dedicated to provisioning. [Okta sign-in redirect guide](https://developer.okta.com/docs/guides/sign-into-web-app-redirect/main/)

2. On the app's **Assignments** tab, assign **NOVABANK-WORKFORCE-BASELINE**. On **Sign On**, edit **OpenID Connect ID Token** and add a claim named `groups`. Select **Filter → Matches regex** and use the exact expression below. Save the settings. [Okta groups claim guide](https://developer.okta.com/docs/guides/customize-tokens-groups-claim/main/)

   ```text
   ^NOVABANK-(WORKFORCE-BASELINE|FINANCE-REPORTING)$
   ```

3. Copy the web app's **Client ID** and **Client secret** from **General**. From the repository root in PowerShell, create the portal's ignored configuration file.

   ```powershell
   New-Item -ItemType Directory -Force secrets | Out-Null
   Copy-Item portal/portal.env.example secrets/portal.env
   ```

   In Bash, use `mkdir -p secrets` and `cp portal/portal.env.example secrets/portal.env`.

4. Fill in the three values in `secrets/portal.env`. The org value is the tenant's HTTPS base URL. For Compose, single-quote the client secret if it contains shell interpolation characters such as `$`.

   ```dotenv
   PORTAL_OKTA_ORG=https://your-demo-org.okta.com
   PORTAL_OKTA_CLIENT_ID=your-web-app-client-id
   PORTAL_OKTA_CLIENT_SECRET='your-web-app-client-secret'
   ```

## Start the portal and verify access

From the repository root, use the Compose add-on and open [the local portal](http://localhost:8082/).

```powershell
docker compose -f compose.yaml -f compose.portal.yaml up -d --build --wait portal
```

1. **Prepare the joiner.** Use a new synthetic Finance employee with a mailbox you control and a pending Finance request in midPoint. Run the [provisioning preview and apply](okta-provisioning.md#run-the-joiner-demo) and verify that the staged Okta account has Workforce Baseline.
2. **Activate in Okta.** Open **Directory → People**, locate the staged test account, and initiate activation. Complete any account verification and authenticator enrollment for the synthetic user. [Okta activation status](https://help.okta.com/okta_help.htm?id=ext_end_user_states)
3. **Prove the denial.** Sign in to the portal as that employee. The employee portal loads. **Open report** returns HTTP 403. Use a private browser window to avoid reusing your Okta administrator session.
4. **Approve and recheck.** The Finance owner approves in midPoint. Run Okta provisioning again with `--apply`. Verify that the Finance group appears in Okta, then sign out of the portal and sign in again to get a new ID token. **Open report** now returns the sample data.

You can also use an employee with Finance already granted to verify the successful path. Use a separate pending employee to capture the denial and approval sequence.

## Troubleshooting

| Result | Check |
| --- | --- |
| Okta reports an invalid redirect URI | Confirm the callback is exactly `http://localhost:8082/oidc/callback` and open the app with `localhost`. |
| Okta denies sign-in to the app | Check activation and confirm that the baseline group is assigned to the app and that the employee belongs to it. |
| Portal reports Workforce Baseline is required | Verify the app's ID token group claim is named `groups` and its filter includes the exact baseline group name. |
| Finance is still denied after approval | Verify Finance membership in Okta, then sign out of the portal and sign in again to refresh the claims. |

The portal is bound to the local workstation. It stores a signed local session with the display name and Finance decision for up to 10 minutes. A portal sign-out clears the local session. The Okta sign-in session has its own lifecycle. Changes to group membership are reflected when the portal receives a new ID token.

The automated test exercises the flow with signed synthetic ID tokens. CI also builds and starts the portal container. The tenant walkthrough verifies the Okta assignment, claim filter, and employee sign-in in your demo org.
