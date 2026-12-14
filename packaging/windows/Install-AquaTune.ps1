#Requires -Version 5.1
# SPDX-License-Identifier: GPL-3.0-only
# Use the script generated beside the matching offline setup executable.
[CmdletBinding()]
param([switch]$CheckOnly)

$ErrorActionPreference = 'Stop'
$Installer = Join-Path $PSScriptRoot 'AquaTune-Setup-@VERSION@-x64.exe'
$ExpectedHash = '@SHA256@'
if (-not (Test-Path -LiteralPath $Installer -PathType Leaf)) {
    throw "Extract the full AquaTune setup ZIP first. Missing $Installer"
}
$ActualHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $Installer).Hash
if ($ActualHash -ne $ExpectedHash) {
    throw 'The installer checksum does not match. Get a fresh copy of the complete setup package.'
}
Write-Host 'AquaTune setup verified.'
if ($CheckOnly) { return }
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or -not [Environment]::Is64BitOperatingSystem) {
    throw 'This package requires 64-bit Windows.'
}
Write-Host 'Installing AquaTune with the built-in Marketplace for this user...'
$AddedPath = [Microsoft.Win32.Registry]::GetValue('HKEY_CURRENT_USER\Software\AquaTune', 'AddedPath', $null)
$Setup = Start-Process -FilePath $Installer -ArgumentList '/S' -Wait -PassThru
if ($Setup.ExitCode -notin 0, 3) {
    throw "AquaTune setup exited with code $($Setup.ExitCode). Close the player and retry."
}
$Root = Join-Path $env:LOCALAPPDATA 'Programs\AquaTune'
$Bin = Join-Path $Root 'bin'
$Cli = Join-Path $Root 'aquatune.exe'
if (-not (Test-Path -LiteralPath $Cli -PathType Leaf)) {
    throw "The installer did not create $Cli"
}
if ($AddedPath -eq $Root) {
    $env:Path = ($env:Path -split ';' | Where-Object {
        [Environment]::ExpandEnvironmentVariables($_.Trim().Trim('"')).Replace('/', '\').TrimEnd('\') -ne $Root
    }) -join ';'
}
if (($env:Path -split ';') -notcontains $Bin) { $env:Path = "$Bin;$env:Path" }
if ($Setup.ExitCode -eq 3) {
    throw 'AquaTune is installed, but Spotify activation failed. Run aquatune setup for details.'
}
& $Cli status
if ($LASTEXITCODE -ne 0) { throw 'AquaTune could not read the installed profile.' }
Write-Host 'Launch Spotifast from Start > AquaTune. In Spotify Desktop, look for Marketplace beside Home.'
Write-Host 'If Spotify was open or missing during setup, quit it after its first launch and run aquatune setup.'
