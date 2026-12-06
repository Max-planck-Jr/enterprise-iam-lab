# Import the first OrangeHRM identity

[Project overview](../README.md) · [Local installation](local-installation.md) · [Workforce lifecycle](workforce-lifecycle.md)

This milestone imports one synthetic person into midPoint. The OrangeHRM record remains authoritative for the person, and midPoint stores the source identifier for future correlation. The script creates a disabled midPoint identity with no credentials or explicit business roles. Access policy and downstream provisioning are later milestones.

```mermaid
sequenceDiagram
    participant H as OrangeHRM
    participant C as Import CLI
    participant M as midPoint
    C->>H: Authorize with PKCE and read the selected employee
    H-->>C: Internal employee number, name, and termination marker
    C->>M: Search by source employee number
    alt No match and apply requested
        C->>M: Create a disabled identity
        C->>M: Search again and confirm the OID
    else One match
        M-->>C: Return the existing OID
    else Multiple matches
        M-->>C: Return matches for manual resolution
    end
```

## Set up the lab record and OAuth client

1. In OrangeHRM, go to **PIM → Add Employee**. Create a synthetic person such as **Maya Laurent**. Leave **Create Login Details** off for this employee. Open the saved employee and copy the number after `empNumber/` in the address bar. This internal number can differ from the displayed Employee ID.
2. Go to **Admin → Configuration → Register OAuth Client**. Click **Add**, name the client **NovaBank HR Import**, and set its redirect URI to `http://127.0.0.1:8765/callback`. Save, then copy the generated **Client ID**.
3. Run these commands from the repository root on the same machine as Docker and your browser. Replace `7` with the internal employee number and `YOUR_CLIENT_ID` with your Client ID. Open the URL printed by the script and grant access using a local OrangeHRM account allowed to read that employee. The callback and token exchange happen automatically.

## Preview, import, and verify

```sh
python scripts/import_employee.py --employee 7 --client-id YOUR_CLIENT_ID
python scripts/import_employee.py --employee 7 --client-id YOUR_CLIENT_ID --apply --verify-repeat
```

The preview prints `WOULD_CREATE orangehrm-local:7` for a new identity. A successful apply prints `CONFIRMED` and an OID. The repeat prints `EXISTS` with the same OID and performs no additional write when it finds the match. In midPoint, open **Users → All users** and search for `hr-orangehrm-local-7`. Check the **Employee number** and disabled administrative status.

| OrangeHRM source | midPoint target |
| --- | --- |
| Internal `empNumber` | `employeeNumber` as `orangehrm-local:<number>` |
| Internal `empNumber` | `name` as `hr-orangehrm-local-<number>` on creation |
| `firstName`, `lastName` | Given name, family name, full name |
| `terminationId` | Records with a termination marker are excluded |

The `orangehrm-local` prefix identifies this one HR instance. A later multi-source setup needs a distinct prefix per source. The importer leaves existing identities intact and stops if more than one matches. Start-date decisions, profile updates, role grants, offboarding and connectors to Okta and Entra are outside this first import.

The CLI reads the ports and initial midPoint administrator password from the local `.env`. Add `--prompt-midpoint-password` if you changed that password. The default administrator is for this local lab. A dedicated, scoped integration account is needed before unattended use. OrangeHRM tokens stay in memory for the run.

Upstream references include the [OrangeHRM OAuth client registration](https://api-starter-orangehrm.readme.io/reference/registering-a-client), [employee API](https://api-starter-orangehrm.readme.io/reference/get-an-employee), and [midPoint Users REST API](https://docs.evolveum.com/midpoint/reference/support-4.10/interfaces/rest/endpoints/users/).
