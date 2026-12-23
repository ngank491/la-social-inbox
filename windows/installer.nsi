; Bản cài đặt Windows của LA Social Inbox — dựng bằng windows/build.sh (cần makensis).
; Cài cho người dùng hiện tại (không cần quyền quản trị) vào %LOCALAPPDATA%\Programs\LA Social Inbox.
; Dữ liệu (kết nối, cài đặt, video) ở %LOCALAPPDATA%\LA Social Inbox — gỡ cài đặt không xóa.
Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64

!ifndef VERSION
  !define VERSION "1.0.0"
!endif
!ifndef STAGE
  !define STAGE "build\stage"
!endif
!ifndef OUTFILE
  !define OUTFILE "..\dist\LA-Social-Inbox-Setup-${VERSION}.exe"
!endif

!define NAME "LA Social Inbox"
!define PUBLISHER "Linh Anh Digital"
!define WEBSITE "https://linhanhdigital.com"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\LASocialInbox"

Name "${NAME}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\${NAME}"
InstallDirRegKey HKCU "${UNINST_KEY}" "InstallLocation"
RequestExecutionLevel user
ManifestDPIAware true
BrandingText "${NAME} ${VERSION} · ${PUBLISHER}"

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${NAME}"
VIAddVersionKey "FileDescription" "Cài đặt ${NAME}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "LegalCopyright" "© 2026 ${PUBLISHER}"

!include "MUI2.nsh"
!define MUI_ICON "app.ico"
!define MUI_UNICON "app.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Phần mềm kết nối Fanpage Facebook: AI tự trả lời bình luận, tin nhắn Messenger và đăng video lên Facebook / YouTube / TikTok.$\r$\n$\r$\nSau khi cài, mở ${NAME} từ biểu tượng ngoài màn hình: giao diện hiện trong trình duyệt. Giữ cửa sổ của phần mềm chạy để AI tự trả lời và đăng bài đúng giờ."
!define MUI_FINISHPAGE_RUN "$INSTDIR\python\python.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "-m lasi.win_app"
!define MUI_FINISHPAGE_RUN_TEXT "Mở ${NAME} ngay"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${STAGE}\app\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Vietnamese"

Section "Cài đặt"
  SetShellVarContext current
  ; Cập nhật: xóa bản cũ (không đụng tới dữ liệu ở %LOCALAPPDATA%\LA Social Inbox)
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\bin"
  SetOutPath "$INSTDIR"
  File /r "${STAGE}\*"
  File "app.ico"
  ; Khi bấm "Mở ngay" ở trang cuối, thư mục làm việc là $INSTDIR\app
  SetOutPath "$INSTDIR\app"

  CreateShortCut "$DESKTOP\${NAME}.lnk" "$INSTDIR\python\python.exe" "-m lasi.win_app" "$INSTDIR\app.ico" 0
  CreateDirectory "$SMPROGRAMS\${NAME}"
  CreateShortCut "$SMPROGRAMS\${NAME}\${NAME}.lnk" "$INSTDIR\python\python.exe" "-m lasi.win_app" "$INSTDIR\app.ico" 0
  CreateShortCut "$SMPROGRAMS\${NAME}\Thư mục dữ liệu.lnk" "$LOCALAPPDATA\${NAME}"
  CreateShortCut "$SMPROGRAMS\${NAME}\Gỡ cài đặt ${NAME}.lnk" "$INSTDIR\uninstall.exe"

  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${UNINST_KEY}" "URLInfoAbout" "${WEBSITE}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\app.ico"
  WriteRegStr HKCU "${UNINST_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\${NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${NAME}"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  RMDir /r "$INSTDIR\bin"
  Delete "$INSTDIR\app.ico"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINST_KEY}"
  MessageBox MB_OK "Đã gỡ ${NAME}. Dữ liệu (kết nối Fanpage, cài đặt, video) vẫn giữ ở $LOCALAPPDATA\${NAME} — xóa thư mục đó nếu không dùng nữa."
SectionEnd
