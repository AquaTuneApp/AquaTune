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
!define MUI_FINISHPAGE_TEXT "Open a new terminal and run aquatune status.$\r$\n$\r$\nLaunch Spotifast from the AquaTune Start menu folder to use Marketplace. To enable it in Spotify Desktop, quit Spotify, then use the option below or run aquatune apply spotify."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!define MUI_FINISHPAGE_RUN_TEXT "Apply AquaTune to Spotify Desktop now"
!define MUI_FINISHPAGE_RUN_FUNCTION ApplySpotify
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function ApplySpotify
    nsExec::ExecToStack '"$INSTDIR\aquatune.exe" apply spotify'
    Pop $0
    Pop $1
    StrCmp $0 0 success
    MessageBox MB_ICONEXCLAMATION|MB_OK "Spotify could not be updated.$\r$\n$1"
    Return
    success:
    MessageBox MB_OK "Open Spotify and select Marketplace next to Home."
FunctionEnd

Section "AquaTune"
    SetShellVarContext current
    SetOutPath "$INSTDIR"
    File /r "${WORK}/AquaTune/*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    WriteRegStr HKCU "${UNKEY}" "DisplayName" "AquaTune"
    WriteRegStr HKCU "${UNKEY}" "Publisher" "AquaTuneApp"
    WriteRegStr HKCU "${UNKEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNKEY}" "DisplayIcon" "$INSTDIR\aquatune.exe"
    WriteRegStr HKCU "${UNKEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "${UNKEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNKEY}" "NoRepair" 1
    CreateDirectory "$SMPROGRAMS\AquaTune"
    SetOutPath "$PROFILE"
    CreateShortCut "$SMPROGRAMS\AquaTune\Spotifast.lnk" "$INSTDIR\spotifast.exe"
    CreateShortCut "$SMPROGRAMS\AquaTune\AquaTune CLI.lnk" "$SYSDIR\cmd.exe" '/d /k ""$INSTDIR\aquatune.exe" --help"' "$INSTDIR\aquatune.exe"
    CreateShortCut "$SMPROGRAMS\AquaTune\Marketplace.lnk" "$INSTDIR\aquatune.exe" "open" "$INSTDIR\aquatune.exe" 0 SW_SHOWMINIMIZED
    nsExec::ExecToStack '"$INSTDIR\aquatune.exe" _integrate install'
    Pop $0
    Pop $1
    StrCmp $0 0 done
    MessageBox MB_ICONEXCLAMATION|MB_OK "AquaTune could not update your PATH.$\r$\n$1" /SD IDOK
    SetErrorLevel 1
    Abort
    done:
SectionEnd

Section "Uninstall"
    SetShellVarContext current
    nsExec::ExecToStack '"$INSTDIR\aquatune.exe" _integrate remove'
    Pop $0
    Pop $1
    StrCmp $0 0 clean
    MessageBox MB_ICONEXCLAMATION|MB_OK "Unable to update PATH.$\r$\n$1" /SD IDOK
    SetErrorLevel 1
    Abort
    clean:
    DeleteRegKey HKCU "${UNKEY}"
    DeleteRegKey /ifempty HKCU "Software\AquaTune"
    Delete "$SMPROGRAMS\AquaTune\Spotifast.lnk"
    Delete "$SMPROGRAMS\AquaTune\AquaTune CLI.lnk"
    Delete "$SMPROGRAMS\AquaTune\Marketplace.lnk"
    RMDir "$SMPROGRAMS\AquaTune"
    !include "${WORK}/uninstall.nsh"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
