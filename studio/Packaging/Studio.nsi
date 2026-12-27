Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"
Name "Simon Studio"
OutFile "SimonStudio-0.1.0-alpha.1-win-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\Simon Studio"
RequestExecutionLevel user
SetCompressor zlib
CRCCheck force
ManifestDPIAware true
ShowInstDetails show
VIProductVersion 0.1.0.0
VIAddVersionKey "ProductName" "Simon Studio"
VIAddVersionKey "CompanyName" "Simon Studio"
VIAddVersionKey "LegalCopyright" "Simon Studio contributors"
VIAddVersionKey "FileDescription" "Simon Studio · Windows x64"
VIAddVersionKey "FileVersion" "0.1.0-alpha.1"
!define MUI_ICON "Simon.ico"
!define MUI_UNICON "Simon.ico"
!define MUI_WELCOMEPAGE_TITLE "Simon Studio"
!define MUI_WELCOMEPAGE_TEXT "Ваши команды, голос и локальная нейросеть на одном компьютере.$\r$\n$\r$\nВсё необходимое для работы без подписки уже внутри. Понадобится около 1,5 ГБ на диске.$\r$\n$\r$\nМикрофон выключен до вашего нажатия. Настройки хранятся на компьютере. Установка не меняет прошивку колонки."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\SimonStudio.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Открыть Simon Studio"
!define MUI_FINISHPAGE_TEXT "Для начала откройте «Диалог» и задайте вопрос. Чтобы выбрать голос, перейдите в «Микрофон и голос».$\r$\n$\r$\nУправление Станцией в этой версии доступно через аудиовыход Windows по Bluetooth."
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"

!macro NotRunning
System::Call 'kernel32::OpenMutexW(i 0x100000, i 0, w "Local\SimonStudio_Desktop_01") p.r0'
${If} $0 != 0
  System::Call 'kernel32::CloseHandle(p r0)'
  MessageBox MB_OK|MB_ICONEXCLAMATION "Сначала закройте Simon Studio."
  Abort
${EndIf}
!macroend

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_OK "Требуется 64-разрядная Windows."
    Abort
  ${EndIf}
  !insertmacro NotRunning
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\Simon Studio"
  SetRegView 64
FunctionEnd
Function un.onInit
  !insertmacro NotRunning
  SetRegView 64
  ${If} $INSTDIR != "$LOCALAPPDATA\Programs\Simon Studio"
     Abort
  ${EndIf}
FunctionEnd

Section "Simon Studio"
  SetShellVarContext current
  SetOutPath "$INSTDIR"
  File /r "payload\*"
  SetOutPath "$INSTDIR\engine"
  SetCompress off
  File /oname=qwen.gguf "qwen.gguf"
  SetCompress auto
  SetOutPath "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortCut "$SMPROGRAMS\Simon Studio.lnk" "$INSTDIR\SimonStudio.exe"
  CreateShortCut "$DESKTOP\Simon Studio.lnk" "$INSTDIR\SimonStudio.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SimonStudio" "DisplayName" "Simon Studio"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SimonStudio" "DisplayVersion" "0.1.0-alpha.1"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SimonStudio" "DisplayIcon" "$INSTDIR\SimonStudio.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SimonStudio" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  ReadRegDWORD $0 HKLM "SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64" "Installed"
  ${If} $0 != 1
    MessageBox MB_YESNO|MB_ICONQUESTION "Для локальной нейросети нужен Microsoft Visual C++ x64. Открыть включённый установщик Microsoft? Windows может запросить права администратора. Команды можно использовать и без модели." /SD IDNO IDNO done
    ExecWait '"$INSTDIR\engine\vc_redist.x64.exe" /install /norestart' $1
    ${If} $1 != 0
    ${AndIf} $1 != 3010
      MessageBox MB_OK "Проверьте установку Visual C++ перед первым разговором."
    ${EndIf}
  ${EndIf}
  done:
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\Simon Studio.lnk"
  Delete "$SMPROGRAMS\Simon Studio.lnk"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\SimonStudio"
  !include "remove.nsh"
  Delete "$INSTDIR\engine\qwen.gguf"
  RMDir "$INSTDIR\engine"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  MessageBox MB_YESNO|MB_ICONQUESTION "Удалить также сохранённые команды и настройки Simon Studio?" /SD IDNO IDNO keep
  Delete "$LOCALAPPDATA\SimonStudio\settings.json"
  RMDir "$LOCALAPPDATA\SimonStudio"
  keep:
SectionEnd
