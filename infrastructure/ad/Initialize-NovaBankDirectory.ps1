# Run from a lab domain controller or an RSAT workstation with delegated setup rights.
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)]
    [string] $Domain
)

$ErrorActionPreference = 'Stop'
Import-Module ActiveDirectory
$directory = Get-ADDomain -Identity $Domain
if ($directory.DNSRoot -ne $Domain) {
    throw 'Supply the full DNS name of the intended lab domain.'
}
$controller = $directory.PDCEmulator
$root = $directory.DistinguishedName

function Initialize-OrganizationalUnit {
    param([string] $Name, [string] $Parent)

    $dn = "OU=$Name,$Parent"
    try {
        $null = Get-ADOrganizationalUnit -Identity $dn -Server $controller
    } catch [Microsoft.ActiveDirectory.Management.ADIdentityNotFoundException] {
        if ($PSCmdlet.ShouldProcess($dn, 'Create lab organizational unit')) {
            New-ADOrganizationalUnit -Name $Name -Path $Parent -Server $controller -ProtectedFromAccidentalDeletion $true
        }
    }
}

Initialize-OrganizationalUnit -Name 'NovaBank' -Parent $root
$lab = "OU=NovaBank,$root"
foreach ($ou in @('People', 'Groups', 'Service Accounts')) {
    Initialize-OrganizationalUnit -Name $ou -Parent $lab
}

$name = 'GG_NovaBank_Finance_Reporting'
$sam = 'NB-Finance-Reporting'
$groups = "OU=Groups,$lab"
$groupDn = "CN=$name,$groups"
try {
    $group = Get-ADGroup -Identity $groupDn -Server $controller
    if ($group.GroupCategory -ne 'Security' -or $group.GroupScope -ne 'Global' -or $group.SamAccountName -ne $sam) {
        throw 'The existing Finance group has an unexpected category, scope, or logon name.'
    }
} catch [Microsoft.ActiveDirectory.Management.ADIdentityNotFoundException] {
    if ($PSCmdlet.ShouldProcess($groupDn, 'Create Global Security group')) {
        New-ADGroup -Name $name -SamAccountName $sam -Path $groups -Server $controller -GroupScope Global -GroupCategory Security
    }
}
Write-Output "NovaBank AD group: $groupDn"
