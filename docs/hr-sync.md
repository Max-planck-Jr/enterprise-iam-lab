# Scheduled OrangeHRM intake

[Project overview](../README.md) · [Single employee import](hr-import.md) · [Joiner policy](joiner-policy.md)

Each run reads current OrangeHRM employees in pages, skips records with termination markers, and correlates by the immutable OrangeHRM employee number. New entries are created disabled in midPoint. The default intake preserves existing identities. Optional profile synchronization updates designated fields on the existing midPoint record. The operator still verifies the start date and applies the baseline policy. Finance Reporting remains governed by its midPoint approval.

## Configure the service account

1. As the midPoint administrator, go to **Configuration → Import object** and import [NovaBank HR Intake Service](../infrastructure/midpoint/hr-sync/import-service-role.xml).
2. In midPoint, create a local identity named `hr-sync.service` with a unique password. Assign **NovaBank HR Intake Service** as **Member**. This account needs only that role.
3. Use your existing **NovaBank HR Import** OAuth Client ID from OrangeHRM. The redirect URI remains `http://127.0.0.1:8765/callback`. Authorize with a lab OrangeHRM account that can read the employee population you intend to synchronize.

## Authorize and verify a local batch

```powershell
python scripts/sync_employees.py authorize --client-id YOUR_CLIENT_ID --midpoint-user hr-sync.service
python scripts/sync_employees.py run
python scripts/sync_employees.py run --apply
```

The authorize command prompts for the midPoint service password and prints the OrangeHRM OAuth URL. Open the URL and choose **Allow Access**. The first run previews what would be created. The apply run creates the disabled identities, and a repeat should count them under `EXISTS`. Add a new synthetic employee in OrangeHRM to verify the next batch before scheduling it.

The credential file is `$HOME/.enterprise-iam-lab/hr-sync.json` in the local operator profile. It holds the service credentials and the current OrangeHRM refresh token. Keep it private to the account running the job. A run replaces the refresh token before calling either system's employee or user endpoints. If OrangeHRM rejects a token or a rotation is interrupted, run the authorize command again. The sync holds an operating-system file lock to prevent overlapping runs that use the same file.

## Schedule on Windows

1. Open **Task Scheduler** and select **Create Task**. Name it **NovaBank HR Intake** and select the same Windows account you used to authorize the sync. On a lab workstation, **Run only when user is logged on** is sufficient while Docker Desktop is running.
2. On **Triggers**, create a trigger that repeats every **5 minutes**. On **Settings**, choose **Do not start a new instance** if the task is already running.
3. On **Actions**, select **Start a program**. Use the full path returned by `(Get-Command python).Source` as **Program/script**. Set **Add arguments** to `scripts/sync_employees.py run --apply`, and set **Start in** to the full repository directory.
4. Save the task and choose **Run** once. Check **Last Run Result** and verify that a newly added synthetic employee appears as disabled in midPoint. To pause the sync, disable the task in Task Scheduler.

The intake task creates one midPoint identity per OrangeHRM employee number. The operator verifies the start date and activates the identity in midPoint. Run or separately schedule [the Finance request command](joiner-policy.md#request-finance-reporting-from-the-orangehrm-subunit) to open approval cases for eligible employees.

[OrangeHRM refresh-token behavior](https://api-starter-orangehrm.readme.io/reference/refreshing-an-access-token)

## Enable profile synchronization

1. Pull the updated repository and recreate the midPoint container to mount the HR schema. The existing named data volumes are reused.

   ```powershell
   git pull --ff-only
   docker compose up -d --wait --wait-timeout 600 midpoint
   ```

2. In midPoint, go to **Configuration → Import object** and reimport [NovaBank HR Intake Service](../infrastructure/midpoint/hr-sync/import-service-role.xml) with **Overwrite** enabled. This updates the existing role with the same OID and preserves its assignment to `hr-sync.service`.
3. Run a preview and then apply.

   ```powershell
   python scripts/sync_employees.py run --profiles
   python scripts/sync_employees.py run --profiles --apply
   ```

The preview labels changes to existing users as `WOULD_UPDATE`. An apply labels verified updates as `UPDATED`. Output lists field names without printing email addresses or phone numbers. When the source leaves a field empty, the sync preserves its existing value. A repeat with the same source data produces no update.

| OrangeHRM source | midPoint field |
| --- | --- |
| Contact Details → Work Email | `emailAddress` |
| Contact Details → Mobile | `telephoneNumber` |
| Contact Details → City | `hrContactCity` |
| Job → Sub Unit | `organizationalUnit`, `hrSubunitId` |
| Job → Location | `hrWorkLocation`, `hrWorkLocationId` |
| Job → Employment Status | `hrEmploymentStatus`, `hrEmploymentStatusId` |

Read the custom fields under **Extension** on the user's record. HR Employment Status is a profile value. Activation and memberships are controlled by the joiner policy. After checking your first apply, set the Windows task arguments to `scripts/sync_employees.py run --profiles --apply` to include these fields on future runs.
