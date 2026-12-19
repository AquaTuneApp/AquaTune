# SPDX-License-Identifier: GPL-3.0-only
Unicode true
Target amd64-unicode
RequestExecutionLevel user
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!define MUI_ICON "..\aquatune.ico"
!define MUI_UNICON "..\aquatune.ico"
!define UNKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\AquaTune"
Name "AquaTune ${VERSION}"
OutFile "${DIST}/AquaTune-Setup-${VERSION}-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\AquaTune"
BrandingText "AquaTune • Windows x64"
!define MUI_FINISHPAGE_TITLE "AquaTune is installed"
Var SetupStatus
!define MUI_FINISHPAGE_TEXT "Marketplace is built into Spotifast.$\r$\n$SetupStatus$\r$\n$\r$\nOpen a new terminal and run aquatune status."
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Section "AquaTune"
    SetShellVarContext current
    StrCpy $2 0
    ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
    ReadRegStr $1 HKCU "${UNKEY}" "Publisher"
    ReadRegStr $3 HKCU "${UNKEY}" "DisplayName"
    StrCmp $0 "" fresh
    StrCmp $0 "$INSTDIR" 0 conflict
    StrCmp $1 "AquaTuneApp" 0 conflict
    StrCmp $3 "AquaTune" 0 conflict
    StrCpy $2 1
    Goto deploy
    fresh:
    StrCmp $1 "" 0 conflict
    StrCmp $3 "" 0 conflict
    deploy:
    InitPluginsDir
    ClearErrors
    SetOutPath "$PLUGINSDIR\AquaTune"
    File /r "${WORK}/AquaTune/*"
    WriteUninstaller "$PLUGINSDIR\AquaTune\Uninstall.exe"
    CreateDirectory "$PLUGINSDIR\Shortcuts"
    SetOutPath "$PROFILE"
    CreateShortCut "$PLUGINSDIR\Shortcuts\Spotifast.lnk" "$INSTDIR\spotifast.exe"
    CreateShortCut "$PLUGINSDIR\Shortcuts\AquaTune CLI.lnk" "$SYSDIR\cmd.exe" '/d /k ""$INSTDIR\aquatune.exe" --help"' "$INSTDIR\aquatune.exe"
    IfErrors conflict
    nsExec::ExecToStack '"$PLUGINSDIR\AquaTune\aquatune.exe" _integrate deploy "$INSTDIR" "$SMPROGRAMS\AquaTune" $2'
    Pop $0
    Pop $1
    StrCmp $0 0 deployed
    conflict:
    MessageBox MB_ICONEXCLAMATION|MB_OK "Cannot install AquaTune. Check for conflicting files or an existing registration.$\r$\n$1" /SD IDOK
    SetErrorLevel 1
    Abort
    deployed:
    nsExec::ExecToStack '"$INSTDIR\aquatune.exe" setup'
    Pop $0
    Pop $SetupStatus
    StrCmp $0 0 ready
    SetErrorLevel 3
    StrCpy $SetupStatus "Run aquatune setup to check your Spotify installation."
    ready:
SectionEnd

Section "Uninstall"
    SetShellVarContext current
    ReadRegStr $0 HKCU "${UNKEY}" "InstallLocation"
    ReadRegStr $1 HKCU "${UNKEY}" "Publisher"
    StrCmp $0 "$INSTDIR" 0 unmanaged
    StrCmp $1 "AquaTuneApp" 0 unmanaged
    ReadRegStr $0 HKCU "${UNKEY}" "DisplayName"
    StrCmp $0 "AquaTune" owned
    unmanaged:
    SetErrorLevel 1
    Abort
    owned:
    InitPluginsDir
    SetOutPath "$PLUGINSDIR\AquaTune"
    File "${WORK}/AquaTune/aquatune.exe"
    File "${WORK}/AquaTune/aquatune.pyz"
    SetOutPath "$PLUGINSDIR\AquaTune\runtime"
    File /r "${WORK}/AquaTune/runtime/*"
    nsExec::ExecToStack '"$PLUGINSDIR\AquaTune\aquatune.exe" _integrate remove "$INSTDIR" "$SMPROGRAMS\AquaTune"'
    Pop $0
    Pop $1
    StrCmp $0 0 clean
    MessageBox MB_ICONEXCLAMATION|MB_OK "Unable to remove AquaTune. Close the player and check for modified files.$\r$\n$1" /SD IDOK
    SetErrorLevel 1
    Abort
    clean:
    DeleteRegKey /ifempty HKCU "${UNKEY}"
    DeleteRegKey /ifempty HKCU "Software\AquaTune"
    RMDir "$SMPROGRAMS\AquaTune"
SectionEnd
