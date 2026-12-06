# Stage a governed joiner in Okta Workforce

[Project overview](../README.md) · [Joiner policy](joiner-policy.md) · [Workforce lifecycle](workforce-lifecycle.md)

Run this step from the repository root against one synthetic employee in the NovaBank lab. OrangeHRM provides the employee record and midPoint holds the approved role membership. The provisioning command stages the Okta account and assigns the matching Okta groups.

| midPoint condition | Okta result |
| --- | --- |
| Identity disabled or Workforce Baseline missing | No Okta operation |
| Identity enabled and Workforce Baseline granted | Staged account and `NOVABANK-WORKFORCE-BASELINE` membership |
| Finance request pending or rejected | Baseline only |
| Finance Reporting granted as a Member | Also add `NOVABANK-FINANCE-REPORTING` |

```mermaid
flowchart TD
    HR["OrangeHRM employee and work email"] --> MP["midPoint identity and granted roles"]
    MP --> E{"Enabled with Workforce Baseline?"}
    E -->|No| S["Skip employee"]
    E -->|Yes| O["Stage account and add baseline group"]
    O --> F{"Finance Reporting Member?"}
    F -->|Yes| G["Add Finance group"]
    F -->|No| B["Keep baseline only"]
```

## One-time setup

1. In midPoint, import [export-role.xml](../infrastructure/midpoint/okta/export-role.xml) through **Configuration → Import object**. Create a synthetic service user named `okta-export.service` with a local password and assign **NovaBank Okta Export**. The role permits REST search for the minimum HR identity fields and granted roles.
2. In your existing Okta Workforce demo org, go to **Directory → Groups** and create two Okta-managed groups named `NOVABANK-WORKFORCE-BASELINE` and `NOVABANK-FINANCE-REPORTING`. Save each group ID from its detail URL. Leave the groups dedicated to this demo.
3. Create an **API Services** app and register the public key for `private_key_jwt`. Grant the following OAuth scopes on **Okta API Scopes** and delegate the corresponding admin permissions to the app through **Admin Roles**. Use lab-only admin permissions and restrict group management to the two lab groups. The app must be able to create and look up a demo user before it has any lab group memberships. [Okta service app setup](https://developer.okta.com/docs/guides/implement-oauth-for-okta-serviceapp/-/main/)

   | Scope | Operation |
   | --- | --- |
   | `okta.users.read` | Correlate accounts and read current memberships |
   | `okta.users.manage` | Create the staged account |
   | `okta.groups.read` | Verify each configured group |
   | `okta.groups.manage` | Assign membership to an Okta-managed group |

4. Obtain an OAuth access token with those scopes using the service app's client credentials and a signed client assertion. The token endpoint is `https://<demo-org>/oauth2/v1/token`. The [Okta service app guide](https://developer.okta.com/docs/guides/implement-oauth-for-okta-serviceapp/-/main/#get-an-access-token) includes the JWT claims and token request. The script prompts for the token and the midPoint service password with hidden input. For scripted runs, inject `NOVABANK_OKTA_ACCESS_TOKEN` and `NOVABANK_OKTA_EXPORT_PASSWORD` through the process environment.

## Run the joiner demo

1. Pick a synthetic employee with a work email and run the [HR profile sync](hr-import.md). Follow the [joiner policy walkthrough](joiner-policy.md) to enable the midPoint identity and assign **NovaBank Workforce Baseline**. For the Finance scenario, use a Finance employee whose automatic Finance request awaits the role owner.
2. Set the org URL, both group IDs, and the OrangeHRM internal employee number. Preview the changes first.

   ```bash
   org='https://your-demo-org.okta.com'
   baseline='REPLACE_WITH_BASELINE_GROUP_ID'
   finance='REPLACE_WITH_FINANCE_GROUP_ID'
   employee=7

   python3 scripts/provision_okta.py --okta-org "$org" --employee "$employee" \
     --baseline-group "$baseline" --finance-group "$finance"
   ```

3. Run the same command with `--apply`. In **Directory → People**, verify that the account is staged and has the baseline group. A pending Finance request yields only the baseline group. The Okta `employeeNumber` is the stable correlation key, for example `orangehrm-local:7`. The work email is the initial login. Existing accounts with a different login or employee number require operator review.
4. Sign in to midPoint as the Finance owner and approve the work item. After the Finance Member assignment appears, run the preview again. It should show `ALREADY_MEMBER NOVABANK-WORKFORCE-BASELINE` and `WOULD_ADD NOVABANK-FINANCE-REPORTING`. Run with `--apply` to add the group and verify membership in Okta. A repeat run should show `ALREADY_MEMBER` for both groups.

If Okta already has this Finance membership while the eligible midPoint employee lacks the role, the command stops for investigation. Account activation, app assignments, profile updates to existing Okta accounts, mover and leaver changes, and scheduled Okta provisioning are later steps. To test the API contract locally without credentials, run `python3 tests/verify_okta_provisioning.py`.

[Okta Users API](https://developer.okta.com/docs/api/openapi/okta-management/management/tag/User/) · [Okta Groups API](https://developer.okta.com/docs/api/openapi/okta-management/management/tag/Group/)
