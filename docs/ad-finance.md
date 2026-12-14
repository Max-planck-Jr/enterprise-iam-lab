# Govern Finance access in Active Directory and IIS

[VMware and Windows setup](#1-connect-the-two-servers) · [Bridge configuration](#5-configure-the-bridge) · [Access test](#6-demonstrate-grant-and-revocation) · [Troubleshooting](ad-troubleshooting.md) · [Client walkthrough](client-demo.md#show-on-premises-access)

**Success means the same employee is denied, granted access after approval and provisioning, then denied again after revocation.** The employee keeps their Windows account throughout.

## Who controls access?

```mermaid
flowchart TD
    HR["OrangeHRM employee"] -->|"Employee number"| MP["midPoint roles"]
    Owner["Finance owner"] -->|"Approval decision"| MP
    MP -->|"Read assignments"| Bridge["Reconciliation on the workstation"]
    Bridge -->|"LDAPS · verify membership"| AD["AD Finance security group"]
    User["Employee browser"] -->|"HTTPS · Windows sign-in"| IIS["IIS Finance site"]
    AD -->|"Group in Windows token"| IIS
    IIS --> Check{"Authorized?"}
    Check -->|Yes| Page["Finance page"]
    Check -->|No| Denied["Access denied"]
```

midPoint governs the business role. The [Python bridge](../scripts/reconcile_ad_finance.py) compares that decision with direct AD group membership for **one pre-created employee**. IIS checks the Windows identity and group when the employee visits the page. IIS makes no live call to midPoint or Okta.

> [!IMPORTANT]
> Approval alone leaves AD unchanged. An engineer must run the bridge with `--apply` for grants **and removals**. The bridge has no continuous schedule, creates no accounts and never disables or deletes AD users. A manual AD grant can persist until the next successful reconciliation. Existing sessions may retain old access until refreshed.

## 1. Connect the two servers

Use two Windows Server 2025 Desktop Experience VMs on an isolated VMware Workstation network. The physical Windows PC runs the bridge and can also test the browser. A domain-joined Windows client gives the most predictable single sign-on demo. Vagrant is optional.

| System | IPv4 address | Preferred DNS | Purpose |
| --- | --- | --- | --- |
| Physical PC, VMware host adapter | `192.168.77.1` | Leave this adapter blank | Python bridge and optional browser |
| DC01 | `192.168.77.10` | `192.168.77.10` | AD DS, DNS and LDAPS |
| IIS01 | `192.168.77.20` | `192.168.77.10` | Domain member and HTTPS site |

1. In **Edit → Virtual Network Editor → Change Settings**, select the dedicated lab VMnet. This example uses **VMnet0 configured as Host-only**. If VMnet0 is already used for bridging, choose a free VMnet instead. Check that the subnet does not overlap Wi-Fi, VPN, VirtualBox or other VMnets.
2. Enter subnet **192.168.77.0** and mask **255.255.255.0**. Enable **Connect a host virtual adapter to this network**, disable VMware DHCP for this network and apply. The editor takes the network address (`.0`). The physical adapter takes a host address (`.1`).
3. On **each VM → Settings → Network Adapter**, select **Custom → the exact same VMnet**. Enable **Connect at power on** and verify **Connected** while running. The generic Host-only choice may use a different network.
4. With two adapters, compare **Advanced → MAC Address** in VMware with `Get-NetAdapter | Format-Table Name,Status,MacAddress` inside the guest. Keep the matching lab adapter active. Disconnect the unused NAT adapter and clear its **Connect at power on** after updates. Adapter numbers alone do not identify the network.
5. On each machine, open `ncpa.cpl` → relevant adapter → **Properties → Internet Protocol Version 4**. Apply the table with the same /24 mask and an empty gateway on the lab interface. Keep the PC's normal internet settings intact. Verify with `ipconfig /all`.

**Checkpoint on the physical PC** — run each PowerShell line separately with both VMs running. [If a VM is unreachable, start here](ad-troubleshooting.md#1-check-the-virtual-network).

```powershell
ping -n 1 192.168.77.10
ping -n 1 192.168.77.20
Get-NetNeighbor -InterfaceAlias 'VMware Network Adapter VMnet0' -AddressFamily IPv4
```

Both guest addresses should acquire real MAC addresses even when ICMP replies are blocked. Substitute your actual interface alias throughout.

## 2. Establish the domain and name resolution

Skip creation on an existing domain. On fresh VMs use elevated Windows PowerShell, rename each guest to `dc01` or `iis01` in Server Manager → Local Server and restart. Run the following on **DC01 only** for a new lab forest. Choose a separate directory recovery password when prompted.

```powershell
Install-WindowsFeature AD-Domain-Services -IncludeManagementTools
Install-ADDSForest -DomainName 'novabank.test' -DomainNetbiosName 'NOVABANK' -InstallDNS
```

After restart, verify `Get-ADDomain` on DC01. On **IIS01**, confirm the domain controller record resolves before joining. Use a lab account authorized to join computers.

```powershell
Resolve-DnsName _ldap._tcp.dc._msdcs.novabank.test -Type SRV
Add-Computer -DomainName 'novabank.test' -Credential (Get-Credential) -Restart
```

After restart, `Test-ComputerSecureChannel` on IIS01 should return `True`. On the **physical PC** check both names.

```powershell
Resolve-DnsName dc01.novabank.test -Type A
Resolve-DnsName iis01.novabank.test -Type A
```

Expect `.10` and `.20` respectively. A personal PC may use home DNS. [Compare direct DNS with local resolution and configure the hosts file](ad-troubleshooting.md#2-check-name-resolution).

## 3. Prepare the AD objects

On **DC01**, run the [initialization script](../infrastructure/ad/Initialize-NovaBankDirectory.ps1) from the repository root with a setup administrator. If you copied just the script to DC01, run it from its folder using `.\Initialize-NovaBankDirectory.ps1 -Domain novabank.test`.

```powershell
.\infrastructure\ad\Initialize-NovaBankDirectory.ps1 -Domain novabank.test
Get-ADGroup 'NB-Finance-Reporting' | Format-List Name,SamAccountName,GroupScope,GroupCategory
```

The script creates NovaBank's People, Groups and Service Accounts OUs and a Global Security group. Its directory name is `GG_NovaBank_Finance_Reporting`. IIS uses the same group's short name `NOVABANK\NB-Finance-Reporting`. Keep this group exclusive to the application and free of nested groups.

**Choose an employee.** In midPoint, check the employee number and Workforce Baseline assignment. The example uses synthetic login `finance.demo` and employee number `orangehrm-local:3`. Replace these with your actual lab values throughout. An existing AD login can differ from the midPoint username. Match on the complete employee number, including the colon. Only the numeric suffix goes to `--employee`.

On **DC01**, check for existing objects first. Reuse an existing match. Resolve duplicates before continuing.

```powershell
Get-ADUser -Filter "employeeNumber -eq 'orangehrm-local:3'" -Properties employeeNumber | Format-List SamAccountName,Enabled,EmployeeNumber,DistinguishedName
Get-ADUser -Filter "SamAccountName -eq 'svc-novabank-finance'" | Format-List Enabled,DistinguishedName
```

Run each creation command **only for a missing account**. Use different passwords. These full paths work in a new PowerShell session without a `$labDn` variable.

```powershell
New-ADUser -Name 'Finance Demo' -SamAccountName 'finance.demo' -UserPrincipalName 'finance.demo@novabank.test' -EmployeeNumber 'orangehrm-local:3' -Department 'Finance' -Path 'OU=People,OU=NovaBank,DC=novabank,DC=test' -AccountPassword (Read-Host 'Employee password' -AsSecureString) -Enabled $true
```

```powershell
New-ADUser -Name 'svc-novabank-finance' -SamAccountName 'svc-novabank-finance' -UserPrincipalName 'svc-novabank-finance@novabank.test' -Path 'OU=Service Accounts,OU=NovaBank,DC=novabank,DC=test' -AccountPassword (Read-Host 'AD bind password' -AsSecureString) -Enabled $true
```

**Delegate membership changes.** In Active Directory Users and Computers enable **View → Advanced Features**. Open **NovaBank → Groups → GG_NovaBank_Finance_Reporting → Properties → Security → Advanced → Add**. Select `svc-novabank-finance`, choose **Allow → This object only** and grant **Write members**. Verify that it can read the group and employee attributes. Keep it out of administrative groups. Leave employee membership to the bridge.

## 4. Configure LDAPS and the Finance site

**DC01** — follow [Microsoft's LDAPS enrollment and verification guide](https://learn.microsoft.com/en-us/windows-server/identity/ad-ds/configure-ldap-signing-certificates). Use a trusted lab CA. The controller certificate needs a private key, Server Authentication and `dc01.novabank.test` in the DNS SAN. Test with `ldp.exe` → **Connection → Connect**, enter the FQDN, port `636` and check **SSL**. A successful connection displays directory information.

**Export public trust material** — open `certlm.msc` on DC01. Find the issuing CA via the controller certificate's **Certification Path**. Export the public CA certificate using **View Certificate → Details → Copy to File → Base-64 encoded X.509**. Include any intermediate CA certificates and the trusted root as consecutive PEM blocks in `novabank-ad-ca.pem`. Transfer only public certificates to the bridge PC. Keep private keys on their respective systems.

**IIS01** — install the features in elevated Windows PowerShell.

```powershell
Install-WindowsFeature Web-Server,Web-Windows-Auth,Web-Url-Auth -IncludeManagementTools
```

1. Install a server certificate with private key for `iis01.novabank.test` in the local computer Personal store. Ensure the browser client trusts the verified lab CA chain. Never bypass a certificate warning.
2. Copy [index.html and web.config](../infrastructure/iis/finance) into `C:\Sites\NovaBankFinance`. In `inetmgr` → **Sites → Add Website**, set name `NovaBankFinance`, that physical path, HTTPS, `192.168.77.20`, port `443` and the matching certificate. Avoid conflicting bindings. Grant read and execute access to the site folder for its application pool identity and the authorized Finance group.
3. At **Sites → NovaBankFinance → Authentication**, enable **Windows Authentication** and disable **Anonymous Authentication**. Leave Basic disabled. In **Authorization Rules**, verify the Finance group allow rule precedes deny-all. If the domain short name differs, update [web.config](../infrastructure/iis/finance/web.config).
4. Restrict inbound LDAPS to the bridge and authorized lab clients, and HTTPS to intended clients. From the **physical PC**, verify both results show `TcpTestSucceeded : True`. [Diagnose failures](ad-troubleshooting.md#3-check-tcp-and-tls).

```powershell
Test-NetConnection dc01.novabank.test -Port 636
Test-NetConnection iis01.novabank.test -Port 443
```

## 5. Configure the bridge

On the **physical PC**, open PowerShell at the repository root with the project's Python environment active. Start the local midPoint stack and complete [read-only export setup](okta-provisioning.md#one-time-setup).

```powershell
python -m pip install -r requirements-ad.txt
New-Item -ItemType Directory -Force .\secrets | Out-Null
if (!(Test-Path .\secrets\ad.json)) { Copy-Item .\ad.example.json .\secrets\ad.json }
```

Compare `secrets/ad.json` to [ad.example.json](../ad.example.json). Verify the controller FQDN, domain DN and exact service account DN. Place the exported file at `secrets/novabank-ad-ca.pem`. Keep `"ca_file": "novabank-ad-ca.pem"` because the bridge resolves it relative to the JSON file. Keep local secrets out of Git.

| Prompt | Identity | Purpose |
| --- | --- | --- |
| midPoint export password | `okta-export.service` | Read midPoint assignments. The existing account is reused independently of Okta. |
| AD bind password | `svc-novabank-finance` | Verify and reconcile group membership over LDAPS |
| Browser Windows credentials | `NOVABANK\finance.demo` or your actual employee login | Test employee access with the employee's AD password |

Optional environment variables for the first two prompts are `NOVABANK_OKTA_EXPORT_PASSWORD` and `NOVABANK_AD_BIND_PASSWORD`. Prefer interactive prompts during setup.

## 6. Demonstrate grant and revocation

Use a synthetic employee with Workforce Baseline. The bridge requires an enabled midPoint identity, both Baseline and Finance Reporting **Member** assignments, and an enabled matching AD account. Owning the role or belonging to the Finance department alone does not qualify.

1. **Preview on the bridge PC.** Replace `3` with the internal HR number. Without `--apply` the connection is read-only.

   ```powershell
   python scripts/reconcile_ad_finance.py --employee 3
   ```

2. **Verify the intended change.** Before approval, expect `ABSENT` for a clean account. Use the [Finance request and approval workflow](joiner-policy.md) and confirm the Member assignment in midPoint. Preview again. Run the following command only when the proposed change matches the approved state.

   ```powershell
   python scripts/reconcile_ad_finance.py --employee 3 --apply
   ```

3. **Verify on DC01** or use **Active Directory Users and Computers → Finance group → Members**.

   ```powershell
   Get-ADGroupMember 'NB-Finance-Reporting' | Select-Object Name,SamAccountName
   ```

4. **Test in a fresh Windows session.** Sign out and back in on a domain client as the employee. Open [NovaBank Finance Reporting](https://iis01.novabank.test/index.html). A personal PC may prompt for the employee's domain credentials. [No prompt or HTTP 401?](ad-troubleshooting.md#5-diagnose-iis-sign-in)
5. **Revoke** the Finance assignment in midPoint while retaining Baseline. Repeat preview, apply, group verification and fresh sign-in. Confirm the AD account still exists.

| Stage | Preview | Result after apply | Fresh browser session |
| --- | --- | --- | --- |
| No grant, no membership | `ABSENT` | No action needed | Denied |
| Approved and absent from AD group | `WOULD_ADD` | `VERIFIED_ADDED` | Finance page |
| Already provisioned | `PRESENT` | No change | Finance page |
| Revoked or unauthorized direct membership | `WOULD_REMOVE` | `VERIFIED_REMOVED` | Denied |

Success displays **NovaBank Finance Reporting** and “Your Windows account has access to the Finance Reporting application.” This is a static test page. Confirm the signed-in identity in IIS logs if needed. A denial proves the authorization control only after you verify authentication succeeded.
