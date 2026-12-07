# Employee portal with Okta sign-in

[Project overview](../README.md) · [Okta provisioning](okta-provisioning.md) · [Workforce lifecycle](workforce-lifecycle.md) · [Integrate another app with Okta](okta-app-integration.md)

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

## 1. Identify the two Okta apps

In **Okta Admin Console → Applications → Applications**, check that you have two separate entries with different Client IDs. Compare the **Client ID** fields under **General → Client Credentials**. An app's display name alone does not tell you how it was registered.

| Okta app type | Job | Local configuration |
| --- | --- | --- |
| API Services | The provisioning script obtains an Okta Management API token using the registered signing key and local private PEM. | `client_id` in `secrets/okta.json` |
| OIDC Web Application | The portal signs in employees and exchanges an authorization code using the web app's credentials. | `PORTAL_OKTA_CLIENT_ID` and `PORTAL_OKTA_CLIENT_SECRET` in `secrets/portal.env` |

If you see the same Client ID in both places, verify that the portal entry has **Authorization Code** and **Sign-in redirect URIs**. If the only existing entry is a service client, create the web app in the next step. [Okta service-client error](https://support.okta.com/help/s/article/400-bad-request-clients-with-application-type-of-service-are-not-allowed-to-access-the-authorize-endpoint)

## 2. Create or check the OIDC web app

1. Open **Applications → Applications → Create App Integration**. Choose **OIDC - OpenID Connect → Web Application → Next**.
2. Name it **NovaBank Employee Portal**. If you already have a service app with a similar name, use **NovaBank Employee Portal - Web** to make it easy to identify.
3. Under **Grant type**, use **Authorization Code**. Set **Sign-in redirect URIs** to exactly `http://localhost:8082/oidc/callback`. For the first test use **Login initiated by → App Only**. During creation choose **Skip group assignment for now** if offered, then save.
4. Under **General → Client Credentials**, confirm **Client secret** authentication and copy the **Client ID** and **Client secret** from that web app. Use both values in step 5.

The portal uses the org authorization server and sends an S256 PKCE challenge when it starts the authorization code flow. [Okta web integration setup](https://developer.okta.com/docs/guides/implement-grant-type/main/)

## 3. Assign the workforce group to the app

1. Open the **web app → Assignments → Assign → Assign to Groups**.
2. Find **NOVABANK-WORKFORCE-BASELINE**, click **Assign**, then click **Done**. If **Everyone** was assigned during creation, remove that app assignment so the baseline group controls eligibility.
3. Under the app's **Assignments**, check that the group is listed. Under **Directory → People → your test employee → Groups**, confirm the employee belongs to it.

Assign the baseline group once. Provisioning manages employee memberships. The portal uses the Finance group to authorize access to the report. [Okta group assignments](https://help.okta.com/en-us/Content/Topics/Apps/apps-assign-applications.htm)

## 4. Configure the groups in the ID token

On the **web app → Sign On** tab (called **Authentication** in some tenants), choose the editor your tenant provides. Use the Federated Claims option if **Add expression** is available.

### Federated Claims

1. Under **Token claims**, click **Add expression**.
2. In **Name**, enter `novabank_groups`. If Okta says `groups` is reserved, use this custom name.
3. In **Expression**, paste the line below. Replace each placeholder with its actual Okta group ID from `baseline_group_id` or `finance_group_id` in `secrets/okta.json`. Keep the single quotes and click **Save**.

   ```text
   user.getGroups({'group.id': {'BASELINE_OKTA_GROUP_ID', 'FINANCE_OKTA_GROUP_ID'}}).![profile.name]
   ```

The expression matches Okta group IDs and returns the names of the groups the employee belongs to. In step 5, configure the portal to read `novabank_groups`. [Okta Federated Claims setup](https://help.okta.com/en-us/content/topics/apps/federated-claims-overview.htm) · [Okta group expressions](https://support.okta.com/help/s/article/how-to-use-getgroups-to-create-a-groups-claim-using-the-unified-claims-feature)

### Legacy groups filter

In **Token claims → Show legacy configuration** or **OpenID Connect ID Token → Edit**, use the built-in **Groups claim** filter. Use the name `groups`, choose **Matches regex**, enter the filter below, and save. Use `groups` as the portal claim setting in step 5. [Okta groups claim guide](https://developer.okta.com/docs/guides/customize-tokens-groups-claim/main/)

```text
^NOVABANK-(WORKFORCE-BASELINE|FINANCE-REPORTING)$
```

## 5. Configure the local portal

From the repository root in PowerShell, create the local configuration from the template if it is missing, then open it to edit.

```powershell
New-Item -ItemType Directory -Force secrets | Out-Null
if (-not (Test-Path '.\secrets\portal.env')) {
    Copy-Item '.\portal\portal.env.example' '.\secrets\portal.env'
}
notepad '.\secrets\portal.env'
```

On Bash, use `mkdir -p secrets` and `cp -n portal/portal.env.example secrets/portal.env`.

Set the Okta tenant's HTTPS base URL and the web app credentials from step 2. Keep the quotes around the secret so Compose reads it literally. The file is local and ignored by Git.

```dotenv
PORTAL_OKTA_ORG=https://your-demo-org.okta.com
PORTAL_OKTA_CLIENT_ID=your-web-app-client-id
PORTAL_OKTA_CLIENT_SECRET='your-web-app-client-secret'
PORTAL_OKTA_GROUPS_CLAIM=novabank_groups
```

For the legacy filter, set `PORTAL_OKTA_GROUPS_CLAIM=groups`. The org value is the tenant URL you use to sign in, with no path or `-admin` suffix.

## 6. Start the portal and verify access

From the repository root, use the Compose add-on and open [the local portal](http://localhost:8082/).

```powershell
docker compose -f compose.yaml -f compose.portal.yaml up -d --build --wait portal
```

1. **Prepare the joiner.** Use a new synthetic Finance employee with a mailbox you control and a pending Finance request in midPoint. Run the [provisioning preview and apply](okta-provisioning.md#run-the-joiner-demo) and verify that the staged Okta account has Workforce Baseline.
2. **Activate in Okta.** Open **Directory → People**, locate the staged test account, and initiate activation. Complete any account verification and authenticator enrollment for the synthetic user. [Okta activation status](https://help.okta.com/okta_help.htm?id=ext_end_user_states)
3. **Prove the denial.** Sign in to the portal as that employee. The employee portal loads. **Open report** returns HTTP 403. Use a private browser window to avoid reusing your Okta administrator session.
4. **Approve and recheck.** The Finance owner approves in midPoint. Run Okta provisioning again with `--apply`. Verify that the Finance group appears in Okta, then sign out of the portal and sign in again to get a new ID token. **Open report** now returns the sample data.

You can also use an employee with Finance already granted to verify the successful path. Use a separate pending employee to capture the denial and approval sequence.

## 7. Show the app in the Okta End-User Dashboard

After direct sign-in works, open the **web app → General → Login → Edit** and save these settings.

| Setting | Value |
| --- | --- |
| Login initiated by | **Either Okta or App** |
| Login flow | **Redirect to app to initiate login (OIDC compliant)** |
| Application visibility | Enable **Display application icon to users**, or clear **Do not display application icon to users** if your console uses that label. |
| Initiate login URI | `http://localhost:8082/login` |
| Sign-in redirect URI | `http://localhost:8082/oidc/callback` |

The initiate login URI starts the sign-in flow. The redirect URI receives the authorization code after sign-in. These settings are saved in Okta, so you can test the tile without recreating the container. [Okta OIDC dashboard settings](https://developer.okta.com/docs/guides/create-an-app-integration/openidconnect/main/)

Open the **End-User Dashboard** in a private window as the assigned employee and click the portal tile. If Okta displays an **App Embed Link** for the integration, you can also copy it from **General** and use it to start sign-in. Both entry points require the portal to be reachable. For this lab, open them on the machine running the portal because the launch URI uses `localhost`. [Copy an app embed link](https://help.okta.com/en-us/Content/topics/apps/apps-show-embed-links.htm)

## Troubleshooting

| Result | Check |
| --- | --- |
| Okta says `groups` is reserved | Use `novabank_groups` in **Add expression**, or edit the built-in filter under **Show legacy configuration**. |
| Okta returns HTTP 400 with `application_type of service` on `/authorize` | Verify that the running portal uses the web app's Client ID. Check that the selected app has the Authorization Code grant. |
| Portal returns HTTP 400 at `/oidc/callback` | Verify that the web app's Client ID and secret are from the same registration and that the configured tenant URL matches the issuer. Start again from `http://localhost:8082/` in a fresh private window. |
| Dashboard tile is missing | Check **Either Okta or App**, icon visibility, and the employee's assignment via the baseline group. Open the End-User Dashboard as the employee. |
| Okta reports an invalid redirect URI | Confirm the callback is exactly `http://localhost:8082/oidc/callback` and open the app with `localhost`. |
| Okta denies sign-in to the app | Check activation and confirm that the baseline group is assigned to the app and that the employee belongs to it. |
| Portal reports Workforce Baseline is required | Verify the configured ID token claim includes the exact baseline group name. Use `PORTAL_OKTA_GROUPS_CLAIM=novabank_groups` for the Federated Claims setup, or the default `groups` for the legacy filter. |
| Finance is still denied after approval | Verify Finance membership in Okta, then sign out of the portal and sign in again to refresh the claims. |

After changing `secrets/portal.env`, recreate the portal container so it reads the new settings.

```powershell
docker compose -f compose.yaml -f compose.portal.yaml up -d --no-deps --force-recreate --wait portal
```

To inspect the running tenant, Client ID, and claim name without printing the client secret, run:

```powershell
docker compose -f compose.yaml -f compose.portal.yaml exec -T portal python -c "import os; print(os.environ['PORTAL_OKTA_ORG']); print(os.environ['PORTAL_OKTA_CLIENT_ID']); print(os.environ.get('PORTAL_OKTA_GROUPS_CLAIM') or 'groups')"
```

The portal is bound to the local workstation. It stores a signed local session with the display name and Finance decision for up to 10 minutes. A portal sign-out clears the local session. The Okta sign-in session has its own lifecycle. Changes to group membership are reflected when the portal receives a new ID token.

The automated test exercises the flow with signed synthetic ID tokens. CI also builds and starts the portal container. The tenant walkthrough verifies the Okta assignment, claim filter, and employee sign-in in your demo org.
