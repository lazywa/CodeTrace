@echo off
setlocal
cd /d "%~dp0"

rem One-click: pack data\ into codetrace-data.zip for the phone app.
rem Import: phone "Connect & Data" -> "Import from zip".
rem Zip contents match the import requirement: submissions-repo\ index\ testdata\.

set "SRC=%~dp0data"
set "OUT=%~dp0codetrace-data.zip"

if not exist "%SRC%\submissions-repo\.git" (
  echo [ERROR] data\submissions-repo\.git not found. Not a valid CodeTrace data folder.
  pause
  exit /b 1
)

if exist "%OUT%" del /q "%OUT%"

powershell -NoProfile -Command "$ErrorActionPreference='Stop'; Compress-Archive -Path '%SRC%\submissions-repo','%SRC%\index','%SRC%\testdata' -DestinationPath '%OUT%' -Force"
if errorlevel 1 (
  echo [ERROR] Failed to create zip.
  pause
  exit /b 1
)

echo [DONE] %OUT%
echo        On phone: "Connect & Data" -> "Import from zip" -> pick this file.
pause
