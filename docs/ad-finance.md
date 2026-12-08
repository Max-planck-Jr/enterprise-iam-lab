# Govern Finance access in Active Directory and IIS

[Roadmap](roadmap.md) · [Architecture](architecture.md) · [Client walkthrough](client-demo.md)

This milestone adds an on-premises application to the NovaBank lab. An engineer pre-stages one synthetic Windows account. midPoint remains the authority for the employee's Finance entitlement. The AD bridge reconciles direct membership in one dedicated security group, and IIS uses Windows Authentication and that group to authorize the Finance page.

```mermaid
flowchart TD
    Identity["OrangeHRM employee"] -->|"Employee number"| MidPoint["Effective midPoint roles"]
    MidPoint -->|"Enabled, Baseline, Finance Member"| Bridge["Finance reconciliation"]
    Bridge -->|"Verify direct group membership over LDAPS"| AD["NovaBank Finance security group"]
    AD -->|"Windows group authorization"| IIS["IIS Finance page"]
```

| Item | Example lab value |
| --- | --- |
| Domain and controller | `novabank.test` and `dc01.novabank.test` |
| Employee location and match key | `OU=People,OU=NovaBank` and AD `employeeNumber` such as `orangehrm-local:7` |
| Group location and directory name | `OU=Groups,OU=NovaBank` and `GG_NovaBank_Finance_Reporting` |
| IIS Windows group name | `NOVABANK\NB-Finance-Reporting` |
| AD write identity | Dedicated account in `OU=Service Accounts,OU=NovaBank` with permission to write the Finance group's `member` attribute |

## Prepare the isolated Windows lab

1. Use a Windows Server lab domain controller, a domain-joined IIS host, and a domain-joined browser client. From the workstation that runs the bridge, verify that the controller's DNS name resolves and TCP 636 is reachable. Install an LDAPS certificate with the controller FQDN and Server Authentication EKU. Export the issuing CA chain as a PEM file for the bridge and restrict LDAPS firewall access to the lab hosts that use it. [Microsoft LDAPS setup](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/configure-ldap-signing-certificates)
2. On the controller or an RSAT admin workstation, run the setup script using a lab account authorized to create the OUs and group.

   ```powershell
   .\infrastructure\ad\Initialize-NovaBankDirectory.ps1 -Domain novabank.test
   ```

3. In **Active Directory Users and Computers**, create or identify an enabled synthetic employee account in **NovaBank → People**. Set its AD `employeeNumber` to the employee number displayed in midPoint. For this scenario, use a unique match that already has Workforce Baseline and whose Finance Reporting request can be approved in midPoint. The bridge expects the internal `orangehrm-local:<number>` value. [Active Directory employeeNumber attribute](https://learn.microsoft.com/en-us/windows/win32/adschema/a-employeenumber)
4. Create an unprivileged user named `svc-novabank-finance` in **NovaBank → Service Accounts**. In the Finance group's **Security → Advanced** settings, grant that user permission to write the group object's membership property only. Confirm that it can also read the employee attribute and group in the NovaBank OUs. Use a separate setup administrator for creating objects.

## Configure the bridge

On the workstation that runs midPoint, create the ignored configuration and put the AD CA PEM next to it in `secrets/`.

```powershell
python -m pip install -r requirements-ad.txt
Copy-Item ad.example.json secrets/ad.json
```

In `secrets/ad.json`, set the matching domain controller FQDN, domain DN, service account DN, and CA file. Keep the existing read-only midPoint export account configured. Use the export password and dedicated AD bind password at the prompts. The optional variables are `NOVABANK_OKTA_EXPORT_PASSWORD` for the existing midPoint export account and `NOVABANK_AD_BIND_PASSWORD` for AD. [midPoint export setup](okta-provisioning.md#one-time-setup)

```powershell
python scripts/reconcile_ad_finance.py --employee 7
python scripts/reconcile_ad_finance.py --employee 7 --apply
```

Replace `7` with the OrangeHRM internal employee number. Before a Finance grant, expect `ABSENT`. After the owner approves, expect `WOULD_ADD`, then `VERIFIED_ADDED`. After the Finance assignment is removed in midPoint, expect `WOULD_REMOVE`, then `VERIFIED_REMOVED`. A repeat apply should report `PRESENT` or `ABSENT` without rewriting correct memberships.

The script changes direct membership only. Use this group for this application alone and keep it free of nested groups. Native ConnId provisioning, automatic AD account lifecycle, and a continuous synchronization schedule are later work.

## Enable the IIS Finance page

1. On the domain-joined IIS host, install `Web-Server`, `Web-Windows-Auth`, and `Web-Url-Auth` with `Install-WindowsFeature`. Copy the contents of [infrastructure/iis/finance](../infrastructure/iis/finance) into a dedicated site directory. Give the app pool identity read access. If the domain uses another NetBIOS name, update the role in `web.config`.
2. In IIS Manager, add a dedicated website pointing to that directory. Bind HTTPS to its lab DNS name with a certificate trusted by the client. Configure the site's **Authentication** page to enable **Windows Authentication** and disable **Anonymous Authentication**. The site's authorization rules should allow only the mapped Finance group and deny everyone else. [IIS Windows Authentication](https://learn.microsoft.com/en-us/iis/configuration/system.webserver/security/authentication/windowsauthentication/) · [IIS URL authorization rules](https://learn.microsoft.com/en-us/iis/configuration/system.webserver/security/authorization/)
3. Sign in to the domain-joined client as the synthetic employee and open the site using its DNS name. Verify access is denied before the grant. After AD reconciliation verifies the grant, use a new Windows sign-in on the client to obtain a refreshed group token, then show that the page opens. Repeat after revocation and verify denial. Confirm the AD account still exists.

For the client walkthrough, show the midPoint approval, the confirmed AD group membership, and the Finance page. Prepare the AD reconciliation and fresh Windows sessions during rehearsal.
