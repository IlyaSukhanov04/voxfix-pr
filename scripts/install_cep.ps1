<#
.SYNOPSIS
  Installs the VoxFix panel for Premiere Pro on Windows. No administrator rights needed.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install_cep.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install_cep.ps1 -Uninstall
#>
[CmdletBinding(SupportsShouldProcess)]
param(
  # Copy the files instead of linking to this folder.
  [switch]$Copy,
  [switch]$Uninstall,
  # Leave Adobe's unsigned-extension setting alone.
  [switch]$SkipDebugMode,
  [string]$ExtensionsDir = (Join-Path $env:APPDATA 'Adobe\CEP\extensions')
)

$ErrorActionPreference = 'Stop'
$id = 'com.voxfix.pr'
$source = Join-Path (Split-Path -Parent $PSScriptRoot) 'cep-panel'
$target = Join-Path $ExtensionsDir $id

function Remove-Installed {
  $item = Get-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue
  if (-not $item) { return }
  if ($item.LinkType) {
    # Deletes the link only. Remove-Item -Recurse could follow it into the source folder.
    if ($PSCmdlet.ShouldProcess($target, 'Remove link')) { $item.Delete() }
    return
  }
  $manifest = Join-Path $target 'CSXS\manifest.xml'
  if (-not (Test-Path -LiteralPath $manifest) -or
      -not (Select-String -LiteralPath $manifest -SimpleMatch $id -Quiet)) {
    throw "$target exists but is not VoxFix. Move it away and run this again."
  }
  if ($PSCmdlet.ShouldProcess($target, 'Remove folder')) {
    Remove-Item -LiteralPath $target -Recurse -Force
  }
}

Remove-Installed
if ($Uninstall) {
  Write-Output 'VoxFix removed. PlayerDebugMode was left as it is, since other extensions may need it.'
  return
}

if (-not $SkipDebugMode) {
  # CEP 11 ships with Premiere Pro 22 to 24, CEP 12 with 25.
  foreach ($version in 11, 12) {
    $key = "HKCU:\Software\Adobe\CSXS.$version"
    if ($PSCmdlet.ShouldProcess($key, 'Set PlayerDebugMode to 1')) {
      if (-not (Test-Path $key)) { New-Item -Path $key -Force | Out-Null }
      Set-ItemProperty -Path $key -Name PlayerDebugMode -Value '1' -Type String
    }
  }
}

if ($PSCmdlet.ShouldProcess($target, 'Install panel')) {
  New-Item -ItemType Directory -Path $ExtensionsDir -Force | Out-Null
  if ($Copy) {
    Copy-Item -LiteralPath $source -Destination $target -Recurse
  } else {
    # A junction works without administrator rights, unlike a symbolic link.
    New-Item -ItemType Junction -Path $target -Target $source | Out-Null
  }
  Write-Output "VoxFix installed at $target"
  Write-Output 'Restart Premiere Pro, then open Window > Extensions > VoxFix.'
}
