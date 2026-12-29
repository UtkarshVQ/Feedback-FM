; The installer: for one person, so it never asks for an administrator. Made by desktop/build.py.
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor /SOLID lzma
!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh

!define GONE "Software\Microsoft\Windows\CurrentVersion\Uninstall\${SLUG}"
!define LINKS "Software\Classes\feedbackfm"

Name "${NAME}"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\${NAME}"
InstallDirRegKey HKCU "${GONE}" "InstallLocation"
BrandingText "${NAME} ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey ProductName "${NAME}"
VIAddVersionKey FileDescription "${NAME} Setup"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey LegalCopyright "Copyright (c) 2026 Utkarsh Singh. MIT licence."

!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Welcome to ${NAME}"
!define MUI_WELCOMEPAGE_TEXT "A radio station that writes and plays its own songs on your computer, with a host you can talk to.$\r$\n$\r$\nThis installs the app. The first time you open it, it helps you set up a station, or takes you straight to a friend's.$\r$\n$\r$\n$_CLICK"
!define MUI_FINISHPAGE_RUN "$INSTDIR\${SLUG}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open ${NAME}"
!define MUI_FINISHPAGE_SHOWREADME ""
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Put it on the desktop"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION OnDesktop
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${LICENCE}"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

!macro ClosedFirst un
Function ${un}ClosedFirst
  again:
  System::Call 'kernel32::OpenMutex(i 0x100000, i 0, t "${SLUG}") p .r0'
  ${If} $0 P<> 0
    System::Call 'kernel32::CloseHandle(p r0)'
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "${NAME} is open. Close it first, then try again." /SD IDCANCEL IDRETRY again
    SetErrorLevel 2
    Quit
  ${EndIf}
FunctionEnd
!macroend
!insertmacro ClosedFirst ""
!insertmacro ClosedFirst "un."

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "${NAME} needs 64-bit Windows 10 or 11." /SD IDOK
    Quit
  ${EndIf}
  Call ClosedFirst
FunctionEnd

Function un.onInit
  Call un.ClosedFirst
FunctionEnd

Function OnDesktop
  CreateShortcut "$DESKTOP\${NAME}.lnk" "$INSTDIR\${SLUG}.exe"
FunctionEnd

Section
  ; Only ever clear a folder that is ours
  ${If} ${FileExists} "$INSTDIR\${SLUG}.exe"
    RMDir /r "$INSTDIR\_internal"
  ${EndIf}
  SetOutPath "$INSTDIR"
  File /r "${FROM}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\${NAME}.lnk" "$INSTDIR\${SLUG}.exe"

  ; Links that start with feedbackfm:
  WriteRegStr HKCU "${LINKS}" "" "URL:Feedback FM"
  WriteRegStr HKCU "${LINKS}" "URL Protocol" ""
  WriteRegStr HKCU "${LINKS}\DefaultIcon" "" "$INSTDIR\${SLUG}.exe,0"
  WriteRegStr HKCU "${LINKS}\shell\open\command" "" '"$INSTDIR\${SLUG}.exe" "%1"'

  WriteRegStr HKCU "${GONE}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${GONE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${GONE}" "Publisher" "Utkarsh Singh"
  WriteRegStr HKCU "${GONE}" "DisplayIcon" "$INSTDIR\${SLUG}.exe"
  WriteRegStr HKCU "${GONE}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${GONE}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${GONE}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${GONE}" "EstimatedSize" ${KB}
  WriteRegDWORD HKCU "${GONE}" "NoModify" 1
  WriteRegDWORD HKCU "${GONE}" "NoRepair" 1

  ; The window is Microsoft's WebView2, which comes with Windows 11 and nearly every Windows 10
  ReadRegStr $0 HKLM "SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" "pv"
  ReadRegStr $1 HKCU "Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" "pv"
  ${If} "$0$1" == ""
    MessageBox MB_YESNO|MB_ICONINFORMATION "${NAME} needs Microsoft's free WebView2 to show its window, and it isn't on this computer. Open the page to get it?" /SD IDNO IDNO skip
    ExecShell "open" "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
    skip:
  ${EndIf}
SectionEnd

Section "Uninstall"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\${SLUG}.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${NAME}.lnk"
  Delete "$DESKTOP\${NAME}.lnk"
  DeleteRegKey HKCU "${GONE}"
  ReadRegStr $0 HKCU "${LINKS}\shell\open\command" ""
  ${If} $0 == '"$INSTDIR\${SLUG}.exe" "%1"'  ; the other version may have them by now
    DeleteRegKey HKCU "${LINKS}"
  ${EndIf}
  ${If} ${FileExists} "$LOCALAPPDATA\${SLUG}\*"
    MessageBox MB_YESNO|MB_ICONQUESTION|MB_DEFBUTTON2 "Also delete your saved songs and stations, and everything the app downloaded? This can't be undone.$\r$\n$\r$\nNo keeps them in $LOCALAPPDATA\${SLUG}." /SD IDNO IDNO keep
    RMDir /r "$LOCALAPPDATA\${SLUG}"
    keep:
  ${EndIf}
SectionEnd
