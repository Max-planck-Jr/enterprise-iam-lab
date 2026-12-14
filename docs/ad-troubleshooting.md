# Troubleshoot NovaBank AD and IIS

[Return to setup](ad-finance.md) · [Access test](ad-finance.md#6-demonstrate-grant-and-revocation)

Start with the symptom you have. Run each line separately in PowerShell on the named machine. A failed test in one layer does not identify a fault in another.

| Symptom | Start here |
| --- | --- |
| Both VMs unreachable from the PC, but VMs can talk to each other | [VMware and ARP](#1-check-the-virtual-network) |
| `DNS name does not exist` or IP works while hostname fails | [Hostname resolution](#2-check-name-resolution) |
| `TcpTestSucceeded : False`, error 10057 or certificate warnings | [TCP and TLS](#3-check-tcp-and-tls) |
| `LDAPSSLConfigurationError`, bad object syntax or reconciliation stopped | [AD and bridge](#4-check-the-bridge) |
| Immediate 401, no password prompt or unexpected access | [Windows Authentication and IIS](#5-diagnose-iis-sign-in) |

## 1. Check the virtual network

**Physical PC** — substitute your VMware interface name if different.

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Format-Table InterfaceAlias,IPAddress,PrefixLength,AddressState
Get-NetRoute -DestinationPrefix '192.168.77.0/24' | Format-Table InterfaceAlias,DestinationPrefix,NextHop,RouteMetric
Test-NetConnection 192.168.77.10 -Port 636 -InformationLevel Detailed
ping -n 1 192.168.77.20
Get-NetNeighbor -InterfaceAlias 'VMware Network Adapter VMnet0' -AddressFamily IPv4
```

- Expect `192.168.77.1/24` on the host adapter. A next hop of `0.0.0.0` means directly connected. Verify the actual `InterfaceAlias` and `SourceAddress` in the detailed test. If the wrong interface wins, check for overlapping VMnet, VPN or VirtualBox subnets before changing routes.
- `Unreachable` with `00-00-00-00-00-00` means Windows has no usable MAC address for that neighbor. With both guests powered on, retry and check the entries for `.10` and `.20`. If both remain unresolved, check the host adapter and each guest's **Custom → VMnet** selection. If only one fails, start with that guest.
- Inside the affected VM, compare `ipconfig /all` and the physical address with VMware's adapter MAC. A second adapter can hold the static IP on the wrong network. [Check both adapters](ad-finance.md#1-connect-the-two-servers) before disconnecting anything.
- `Reachable` or `Stale` with a real MAC means Windows learned a neighbor address. A stale record alone cannot prove current connectivity. Continue with TCP tests even if ping gets no reply.

[Microsoft neighbor cache reference](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netneighbor)

## 2. Check name resolution

**Physical PC** — compare a normal lookup with direct queries to DC01.

```powershell
Resolve-DnsName dc01.novabank.test -Type A
Resolve-DnsName iis01.novabank.test -Type A
Resolve-DnsName dc01.novabank.test -Type A -Server 192.168.77.10 -DnsOnly -NoHostsFile
Resolve-DnsName iis01.novabank.test -Type A -Server 192.168.77.10 -DnsOnly -NoHostsFile
```

**Direct queries return the right IPs but normal lookups fail.** On a personal PC, open the hosts file from elevated PowerShell.

```powershell
notepad.exe "$env:SystemRoot\System32\drivers\etc\hosts"
```

Add or correct these entries, save the existing file without a `.txt` extension, run `ipconfig /flushdns` and repeat the normal lookups.

```text
192.168.77.10 dc01.novabank.test
192.168.77.20 iis01.novabank.test
```

These entries only resolve two names on this PC. Domain members need AD DNS for service discovery. Keep the PC's Wi-Fi DNS settings unchanged.

**DC01 itself returns a missing or wrong record.** On DC01 open **DNS Manager → Forward Lookup Zones → novabank.test**. Check both A records, especially for unintended NAT addresses. Verify guest IPs before correcting DNS. A timeout instead calls for checking connectivity and `Get-Service DNS` on DC01.

**Direct lookup works but TCP 53 fails.** A normal DNS query can use UDP. Test `Resolve-DnsName dc01.novabank.test -Server 192.168.77.10 -Type A -TcpOnly -NoHostsFile`. Error `10057` describes an unconnected socket. It does not identify the blocking device. Compare the PC with IIS01 and revisit neighbor resolution.

[Microsoft DNS query options](https://learn.microsoft.com/en-us/powershell/module/dnsclient/resolve-dnsname) · [Windows socket errors](https://learn.microsoft.com/en-us/windows/win32/winsock/windows-sockets-error-codes-2)

## 3. Check TCP and TLS

**Physical PC** — compare numeric connectivity with the [hostname checks](ad-finance.md#4-configure-ldaps-and-the-finance-site). Repeat the DC01 tests from **IIS01** to isolate a host-specific failure.

```powershell
Test-NetConnection 192.168.77.10 -Port 53
Test-NetConnection 192.168.77.10 -Port 389
Test-NetConnection 192.168.77.10 -Port 636
Test-NetConnection 192.168.77.20 -Port 443
```

TCP 53 and 389 are diagnostic comparisons. The bridge uses **636** and the browser uses **443**. Neither requires opening every diagnostic port to the physical PC.

| Observation | Next check |
| --- | --- |
| IP works, name fails | Verify the resolved address. Keep the FQDN for TLS. |
| IIS01 reaches DC01, PC fails | Check the PC's source address, VMnet and firewall rule scope on DC01. |
| Both clients fail | Verify the relevant server is listening on its lab address or all interfaces. |
| Port opens but certificate check fails | Check server name, validity, private key and trusted issuer chain. TCP alone cannot validate TLS. |

**DC01** — run as administrator.

```powershell
Get-Service NTDS,DNS,Netlogon,KDC
Get-NetTCPConnection -State Listen | Where-Object { $_.LocalPort -in 53,389,636 } | Format-Table LocalAddress,LocalPort
Get-ChildItem Cert:\LocalMachine\My | Format-List Subject,DnsNameList,Issuer,NotAfter,HasPrivateKey,EnhancedKeyUsageList
```

If 389 listens but 636 fails, check the LDAPS certificate and test with `ldp.exe`. AD DS can also use its NTDS service certificate store. A successful local TLS connection followed by a failed remote TCP connection points back to the network path or firewall.

**IIS01** — check the website and its HTTPS binding.

```powershell
Get-Service W3SVC
Get-NetTCPConnection -State Listen -LocalPort 443
Import-Module WebAdministration
Get-Website -Name NovaBankFinance
Get-WebBinding -Name NovaBankFinance -Protocol https
```

**On the affected server**, run `Get-NetConnectionProfile` and open `wf.msc` → **Inbound Rules**. Check enabled rules, protocol, port, active profile and remote IP scope. A Domain-only rule will not apply on a Public network. Verify domain DNS and connectivity before changing profile settings. Keep firewalls enabled and scope any lab exception to authorized source addresses.

[Microsoft TCP diagnostics](https://learn.microsoft.com/en-us/powershell/module/nettcpip/test-netconnection) · [AD ports](https://learn.microsoft.com/en-us/troubleshoot/windows-server/active-directory/config-firewall-for-ad-domains-and-trusts)

## 4. Check the bridge

**Bad object name syntax on DC01.** A missing `$labDn` can produce `OU=Service Accounts,`. Use the complete paths in [AD setup](ad-finance.md#3-prepare-the-ad-objects). Confirm the OU exists before creating the account.

```powershell
Get-ADOrganizationalUnit -Identity 'OU=Service Accounts,OU=NovaBank,DC=novabank,DC=test'
Get-ADUser 'svc-novabank-finance' | Format-List Enabled,DistinguishedName
```

**LDAPSSLConfigurationError on the physical PC.** First check the configured CA file, before changing credentials. Run these checks from the repository root in the same Python environment as the bridge.

```powershell
$config = Get-Content .\secrets\ad.json -Raw | ConvertFrom-Json
$ca = Join-Path .\secrets $config.ca_file
$ca
Test-Path -LiteralPath $ca -PathType Leaf
Get-Content -LiteralPath $ca -TotalCount 1
python -c "import ssl,sys; ssl.create_default_context(cafile=sys.argv[1]); print('CA file loaded')" "$ca"
```

For the example configuration expect `.\secrets\novabank-ad-ca.pem`, `True`, `-----BEGIN CERTIFICATE-----` and `CA file loaded`. Check for an extra `secrets/` prefix or hidden `.txt` extension. For a single **binary DER** public CA certificate, convert once with `certutil -encode .\secrets\novabank-ad-ca.cer .\secrets\novabank-ad-ca.pem`. Renaming a binary file cannot convert it.

**Verify the TLS handshake** using the same variables. This checks the configured hostname and chain without sending credentials.

```powershell
python -c "import socket,ssl,sys; h=sys.argv[1]; c=ssl.create_default_context(cafile=sys.argv[2]); s=c.wrap_socket(socket.create_connection((h,636),timeout=10),server_hostname=h); print(s.version()); s.close()" "$($config.host)" "$ca"
```

| Symptom | Action |
| --- | --- |
| CA loads but handshake fails | Verify the controller FQDN, certificate dates and CA chain. Keep certificate validation enabled. |
| AD bind fails | Compare the actual service account DN with `bind_dn`, enabled state and bind password. |
| midPoint HTTP 401 | Check the midPoint export account and its password separately. |
| Employee match fails | Require exactly one account in NovaBank → People with the exact `employeeNumber`. Stop on duplicates. |
| `AD_ACCOUNT_DISABLED` | Investigate why AD disabled this account before granting access. |
| Preview works but update reports insufficient rights | Verify **Write members** on the exact Finance group for the bind account. |
| Unexpected `ABSENT` or `WOULD_REMOVE` | Check effective status and both Member assignments. Verify the intended state before applying. |

A failed run leaves access unverified. Recheck actual membership before reporting success or retrying.

## 5. Diagnose IIS sign-in

**Physical PC** — inspect the unauthenticated response without sending a password.

```powershell
curl.exe --http1.1 -I https://iis01.novabank.test/index.html
```

An initial HTTP 401 with `WWW-Authenticate: Negotiate` and possibly `WWW-Authenticate: NTLM` is a normal Windows sign-in challenge. A browser may respond silently. InPrivate mode does not guarantee a prompt.

1. **No challenge headers.** On IIS01 confirm the HTTPS binding reaches **NovaBankFinance**. At the site level check Windows Authentication enabled, Anonymous disabled, and installed Windows Authentication and URL Authorization features. Review **Windows Authentication → Providers** against domain policy.
2. **Prompt appears.** Use `NOVABANK\` followed by the AD employee's actual `SamAccountName` and their AD password. `finance.demo` is an example. The page has no HTML login form.
3. **No prompt or wrong identity.** Prefer a domain-joined browser client signed in as the employee. If the personal PC cannot negotiate an allowed method, use that client rather than weakening NTLM policy. To test explicit credentials separately, run these lines on the PC with your actual employee login.

   ```powershell
   $cred = Get-Credential -UserName 'NOVABANK\finance.demo' -Message 'Employee AD password'
   (Invoke-WebRequest -Uri 'https://iis01.novabank.test/index.html' -Credential $cred -UseBasicParsing).StatusCode
   ```

4. **Still denied.** In IIS Manager find the site ID under **Sites**. On IIS01 inspect the latest request for `/index.html` in the site's logging directory, normally `C:\inetpub\logs\LogFiles\W3SVC<site-ID>`. Match the timestamp (W3C uses UTC), client address and final response. Read `cs-username`, `sc-status`, `sc-substatus` and `sc-win32-status` using the file's `#Fields` line. Check the final request after the challenge. A 401 alone cannot prove that a password is wrong.
5. **Correct identity, wrong access.** Compare direct AD membership with [the expected state](ad-finance.md#6-demonstrate-grant-and-revocation). Check the site's authorization rules, NTFS read permissions and group short name. Sign out of Windows and back in after changes. On a domain client run `whoami /groups` as the employee to inspect the new token. If an unauthorized employee sees the page, stop the demo and check for alternate grants, nested groups, a different website or cached identity.

[Windows Authentication](https://learn.microsoft.com/en-us/iis/configuration/system.webserver/security/authentication/windowsauthentication/) · [IIS authorization](https://learn.microsoft.com/en-us/iis/configuration/system.webserver/security/authorization/) · [IIS status and substatus codes](https://learn.microsoft.com/en-us/troubleshoot/developer/webapps/iis/health-diagnostic-performance/http-status-code)
