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

4. From the repository root, install the signing dependencies and copy the [settings template](../okta.example.json) once.

   ```powershell
   python -m pip install -r requirements-okta.txt
   New-Item -ItemType Directory -Force secrets | Out-Null
   Copy-Item okta.example.json secrets/okta.json
   ```

   If you already use a `.venv` on Windows, run Python through it directly. The quoted path and PowerShell call operator also work when the repository path contains spaces.

   ```powershell
   & '.\.venv\Scripts\python.exe' -m pip install -r requirements-okta.txt
   ```

   Use `& '.\.venv\Scripts\python.exe'` in place of `python` in the commands below.

   On Bash, use `python3`, `mkdir -p secrets`, and `cp okta.example.json secrets/okta.json`.

5. Fill in `secrets/okta.json` with your demo org URL, API Services client ID, the registered public key's **Key ID** (`kid`), and the two group IDs. Set `private_key_file` to your matching **RSA private PEM**. Either place it at `secrets/okta-private.pem` and keep the sample value, or use its existing absolute path. In Windows JSON paths, forward slashes work, for example `C:/keys/okta-private.pem`. Relative paths are resolved from the JSON file. The `secrets/` directory and PEM files are ignored by Git.

   | JSON field | Value |
   | --- | --- |
   | `baseline_group_id` | Okta ID of `NOVABANK-WORKFORCE-BASELINE` |
   | `finance_group_id` | Okta ID of `NOVABANK-FINANCE-REPORTING` |

   Set these two group IDs once per demo tenant and reuse them for each employee.

### Verify OAuth independently

```powershell
python scripts/okta_token.py
```

The helper signs a fresh client assertion with the private PEM and exchanges it for an access token at your org's `/oauth2/v1/token` endpoint. A successful check prints `OKTA_TOKEN_OK`, the reported lifetime, and the scopes. The provisioning command calls the same helper and uses the token in memory. Running the standalone check is optional. An encrypted PEM prompts for a passphrase or reads `NOVABANK_OKTA_KEY_PASSWORD`. [Okta client credentials flow](https://developer.okta.com/docs/guides/implement-oauth-for-okta-serviceapp/-/main/#get-an-access-token)

If the app requires **DPoP**, the helper generates a separate proof key in memory, handles Okta's nonce challenge, and reports `OKTA_TOKEN_OK DPoP`. Provisioning uses the same key during its run to sign each Okta API request. [Okta DPoP for Okta APIs](https://developer.okta.com/docs/guides/dpop/oktaresourceserver/main/)

## Run the joiner demo

Use the [browser walkthrough](client-demo.md#engineer-rehearsal) for a live Finance approval with automatic Okta group assignment. The steps below cover account preparation and manual provisioning.

1. Pick a synthetic employee with a work email and run the [HR profile sync](hr-import.md). Follow the [joiner policy walkthrough](joiner-policy.md) to enable the midPoint identity and assign **NovaBank Workforce Baseline**. For the Finance scenario, use a Finance employee whose automatic Finance request awaits the role owner.
2. Replace `7` with the OrangeHRM internal employee number and preview the changes.

   ```powershell
   python scripts/provision_okta.py --employee 7
   ```

   The command uses `secrets/okta.json` by default and prompts for the password set in midPoint for `okta-export.service`. Use `--okta-config <file>` for another local configuration, or inject `NOVABANK_OKTA_EXPORT_PASSWORD` for unattended runs.

3. Review the preview. For a new employee whose Finance role has already been granted, expect:

   ```text
   WOULD_STAGE orangehrm-local:7
   WOULD_ADD NOVABANK-WORKFORCE-BASELINE
   WOULD_ADD NOVABANK-FINANCE-REPORTING
   ```

   The preview leaves Okta unchanged. Run the same command with `--apply` when the expected groups appear. In **Directory → People**, verify that the account is staged and has the baseline group. A pending Finance request yields only the baseline group. The Okta `employeeNumber` is the stable correlation key, for example `orangehrm-local:7`. The work email is the initial login. Provisioning searches Okta by employee number or login, then verifies an existing match by its Okta user ID. Conflicting matches require operator review.
4. If the Finance request is still pending, sign in to midPoint as the Finance owner and approve the work item. After the Finance Member assignment appears, run the preview again. It should show `ALREADY_MEMBER NOVABANK-WORKFORCE-BASELINE` and `WOULD_ADD NOVABANK-FINANCE-REPORTING`. Run with `--apply` to add the group and verify membership in Okta. A repeat run should show `ALREADY_MEMBER` for both groups.

If Okta already has this Finance membership while the eligible midPoint employee lacks the role, the command stops for investigation. Use the [portal walkthrough](employee-portal.md) for activation and app assignment and the [leaver walkthrough](leaver.md) for revocation. Use the [mover walkthrough](mover.md) to remove Finance access after a transfer. Scheduled workforce-wide provisioning and profile updates to existing Okta accounts are separate from the single-employee demo. Run `python3 tests/verify_okta_provisioning.py` and `python3 tests/verify_okta_token.py` for local checks with synthetic credentials.

## Troubleshooting

| Result | Check |
| --- | --- |
| PowerShell reports `CommandNotFoundException` on a path with spaces | Run the virtual environment's Python with the quoted PowerShell command shown in setup. |
| `invalid_scope` | Verify the four grants on the app's **Okta API Scopes** tab. |
| `invalid_client` or `unauthorized_client` | Verify the Client ID, registered public key ID, and matching private PEM. Confirm the app is enabled and uses **Client Credentials** with **Public key/Private key** authentication. |
| DPoP error after the automatic nonce retry | Verify the tenant URL and synchronize the workstation clock. |
| Token endpoint returns HTML | Use the tenant's base URL, such as `https://your-demo-org.okta.com`. Omit `-admin` and any path. |
| `NOT_ELIGIBLE` | Check that the employee exists in midPoint, is effectively enabled, and has **NovaBank Workforce Baseline** with the **Member** relation. |
| Okta API returns HTTP 403 after a successful token check | Verify the app's delegated admin role and resource set. |
| An older checkout returns HTTP 400 on `GET /api/v1/users/<encoded-email>` | Pull the latest `main` and rerun the preview. The current version searches by login and verifies matches by Okta user ID. |

For token failures, the helper reports Okta's request ID when available. [Find the request in the Okta System Log](https://support.okta.com/help/s/article/how-to-find-x-okta-request-id?language=en_US)

[Okta Users API](https://developer.okta.com/docs/api/openapi/okta-management/management/tag/User/) · [Okta Groups API](https://developer.okta.com/docs/api/openapi/okta-management/management/tag/Group/)

For callers that already supply a bearer token, the command also accepts `--okta-org`, `--baseline-group`, and `--finance-group` together. In that mode it uses `NOVABANK_OKTA_ACCESS_TOKEN` or prompts for the token. The standalone helper accepts `--print-token` for a local consumer that needs a bearer token directly. For a DPoP-bound token, run provisioning with the JSON configuration so it can retain the proof key during the run.
