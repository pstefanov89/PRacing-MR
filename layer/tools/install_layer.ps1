# Registers the PRacing MR OpenXR API layer as an implicit layer (HKLM). Needs an elevated PowerShell.
#   .\install_layer.ps1              register build\Release\XR_APILAYER_PRACINGLAB.json
#   .\install_layer.ps1 -Manifest X  register another manifest path
#   .\install_layer.ps1 -Uninstall   remove all PRacing MR entries
# Temporary disable without uninstalling: set env var DISABLE_XR_APILAYER_PRACINGLAB=1 before starting the game.
param(
    [string]$Manifest,
    [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'
$LayerJson = 'XR_APILAYER_PRACINGLAB.json'
$Key = 'HKLM:\SOFTWARE\Khronos\OpenXR\1\ApiLayers\Implicit'

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this script from an elevated (Administrator) PowerShell.'
}

if (-not (Test-Path $Key)) { New-Item -Path $Key -Force | Out-Null }

# Old entries (other build folders) are always removed, so only one copy is loaded.
foreach ($name in (Get-Item -LiteralPath $Key).Property) {
    if ($name -like "*$LayerJson") {
        Remove-ItemProperty -LiteralPath $Key -Name $name
        Write-Host "removed: $name"
    }
}

if (-not $Uninstall) {
    if (-not $Manifest) { $Manifest = Join-Path $PSScriptRoot "..\..\build\Release\$LayerJson" }
    $full = (Resolve-Path -LiteralPath $Manifest).Path
    $dll = Join-Path (Split-Path $full) 'XR_APILAYER_PRACINGLAB.dll'
    if (-not (Test-Path -LiteralPath $dll)) { throw "DLL not found next to manifest: $dll" }
    New-ItemProperty -LiteralPath $Key -Name $full -PropertyType DWord -Value 0 -Force | Out-Null
    Write-Host "registered: $full"
}

Write-Host ''
Write-Host 'Implicit OpenXR layers now registered (0 = enabled):'
$props = Get-ItemProperty -LiteralPath $Key
foreach ($name in (Get-Item -LiteralPath $Key).Property) {
    Write-Host ("  {0} = {1}" -f $name, $props.$name)
}
