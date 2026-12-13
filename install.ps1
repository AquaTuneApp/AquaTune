# SPDX-License-Identifier: GPL-3.0-only
# The script block keeps installer variables local when piped into PowerShell.
& {
    $ErrorActionPreference = 'Stop'
    if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or
        -not [Environment]::Is64BitOperatingSystem -or $PSVersionTable.PSVersion -lt [Version]'5.1') {
        throw 'AquaTune requires 64-bit Windows and PowerShell 5.1 or newer.'
    }
    $Url = 'https://github.com/AquaTuneApp/AquaTune/releases/download/v0.1.0-preview.1/AquaTune-Setup-0.1.0-x64.exe'
    $Expected = '4498ec94b57acf8ffd33e8a6da275b6cb91a750d4b78b17296e54770e966db18'
    $Folder = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName())
    $Setup = Join-Path $Folder 'AquaTune-Setup.exe'
    New-Item -ItemType Directory -Path $Folder | Out-Null
    try {
        $ProgressPreference = 'SilentlyContinue'
        Write-Host 'Downloading AquaTune for Windows with Marketplace...'
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $Setup
        if ((Get-FileHash -LiteralPath $Setup -Algorithm SHA256).Hash -ne $Expected) {
            throw 'AquaTune checksum mismatch. Nothing was installed.'
        }
        $Process = Start-Process -FilePath $Setup -ArgumentList '/S' -Wait -PassThru
        if ($Process.ExitCode -ne 0) {
            throw "AquaTune setup exited with code $($Process.ExitCode). Quit the player and retry."
        }
        $Bin = Join-Path $env:LOCALAPPDATA 'Programs\AquaTune'
        if (($env:Path -split ';') -notcontains $Bin) { $env:Path = "$Bin;$env:Path" }
        & (Join-Path $Bin 'aquatune.exe') status
        if ($LASTEXITCODE -ne 0) { throw 'Could not read the AquaTune profile.' }
        Write-Host 'Open Marketplace next to Home. If Spotify was open or missing, quit it after its first launch and run aquatune setup.'
    } finally {
        if (Test-Path -LiteralPath $Setup) { Remove-Item -LiteralPath $Setup -Force }
        [IO.Directory]::Delete($Folder)
    }
}
