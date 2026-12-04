Unicode true
RequestExecutionLevel user
Name "Bible"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\Bible"
InstallDirRegKey HKCU "Software\Bible" "InstallDir"
ShowInstDetails show
ShowUninstDetails show
VIProductVersion "${VERSION_NUMBER}"
VIAddVersionKey "ProductName" "Bible"
VIAddVersionKey "FileDescription" "Bible Windows installer"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Bible contributors"

!include "MUI2.nsh"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "French"

Section "Bible"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  ; Recover the previous installation if the setup was interrupted during a swap.
  IfFileExists "$INSTDIR\runtime\bin\Bible.exe" stage
  IfFileExists "$INSTDIR\runtime.previous\bin\Bible.exe" 0 stage
  ClearErrors
  Rename "$INSTDIR\runtime.previous" "$INSTDIR\runtime"
  IfErrors failed
stage:
  RMDir /r "$INSTDIR\runtime.staging"
  SetOutPath "$INSTDIR\runtime.staging"
  ClearErrors
  File /r "${BUNDLE}\*"
  IfErrors failed
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\runtime.previous"
  IfFileExists "$INSTDIR\runtime\bin\Bible.exe" 0 activate
  ClearErrors
  Rename "$INSTDIR\runtime" "$INSTDIR\runtime.previous"
  IfErrors failed
activate:
  ClearErrors
  Rename "$INSTDIR\runtime.staging" "$INSTDIR\runtime"
  IfErrors restore
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Bible" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Bible" "DisplayName" "Bible"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Bible" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Bible" "DisplayIcon" "$INSTDIR\runtime\bin\Bible.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Bible" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Bible" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Bible" "NoRepair" 1
  CreateShortCut "$SMPROGRAMS\Bible.lnk" "$INSTDIR\runtime\bin\Bible.exe"
  RMDir /r "$INSTDIR\runtime.previous"
  Goto done
restore:
  Rename "$INSTDIR\runtime.previous" "$INSTDIR\runtime"
failed:
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\runtime.staging"
  SetErrorLevel 1
  IfSilent +2
  MessageBox MB_OK|MB_ICONSTOP "$(InstallFailed)"
  Abort
done:
SectionEnd

LangString InstallFailed ${LANG_ENGLISH} "Bible setup could not replace the application files. Close Bible before retrying."
LangString InstallFailed ${LANG_FRENCH} "Bible n'a pas pu remplacer les fichiers de l'application. Fermez Bible avant de réessayer."

Section "Uninstall"
  SetShellVarContext current
  ; The application profile is a separate directory under LOCALAPPDATA.
  RMDir /r "$INSTDIR\runtime"
  IfFileExists "$INSTDIR\runtime\bin\Bible.exe" failed
  RMDir /r "$INSTDIR\runtime.previous"
  RMDir /r "$INSTDIR\runtime.staging"
  Delete "$SMPROGRAMS\Bible.lnk"
  DeleteRegKey HKCU "Software\Bible"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\Bible"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Goto done
failed:
  SetErrorLevel 1
  IfSilent +2
  MessageBox MB_OK|MB_ICONSTOP "$(UninstallFailed)"
  Abort
done:
SectionEnd

LangString UninstallFailed ${LANG_ENGLISH} "Close Bible before uninstalling it."
LangString UninstallFailed ${LANG_FRENCH} "Fermez Bible avant de la désinstaller."
