@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul

REM ============================================================
REM  Biz-Flow → GitHub update with assigned ISO 29110 version
REM  Usage:
REM    update-github.bat 1.5.1
REM    update-github.bat 1.5.1 "Fix WHT address export"
REM    update-github.bat 1.6.0 "Add new feature" /DRY
REM    update-github.bat 1.5.1 "notes" /NOALL
REM
REM  Default: update VERSION + CHANGELOG, commit tracked changes,
REM           create tag x.y.z, push main + tags to GitHub.
REM ============================================================

cd /d "%~dp0"
if errorlevel 1 (
  echo [ERROR] Cannot cd to script directory.
  exit /b 1
)

set "VERSION=%~1"
set "NOTES=%~2"
set "DRY="
set "ALLTRACKED=--all-tracked"

if "%VERSION%"=="" goto :usage
if /I "%VERSION%"=="/?" goto :usage
if /I "%VERSION%"=="-h" goto :usage
if /I "%VERSION%"=="--help" goto :usage

REM Optional flags in arg 2/3/4
if /I "%~2"=="/DRY" (
  set "NOTES="
  set "DRY=--dry-run"
)
if /I "%~2"=="/NOALL" (
  set "NOTES="
  set "ALLTRACKED="
)
if /I "%~3"=="/DRY" set "DRY=--dry-run"
if /I "%~3"=="/NOALL" set "ALLTRACKED="
if /I "%~4"=="/DRY" set "DRY=--dry-run"
if /I "%~4"=="/NOALL" set "ALLTRACKED="

REM Pick Python: venv first, then py launcher, then python
set "PY="
if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"
if not defined PY (
  where py >nul 2>&1 && set "PY=py -3"
)
if not defined PY (
  where python >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo [ERROR] Python not found. Activate venv or install Python.
  exit /b 1
)

where git >nul 2>&1
if errorlevel 1 (
  echo [ERROR] git not found in PATH.
  exit /b 1
)

echo.
echo ========================================
echo  Biz-Flow GitHub release
echo  Version : %VERSION%
echo  Notes   : %NOTES%
echo  Repo    : %CD%
echo ========================================
echo.

if not defined DRY (
  echo This will:
  echo   1^) Write VERSION + CHANGELOG.md  ^(x.y.z^)
  echo   2^) Commit tracked changes + release files
  echo   3^) Create git tag %VERSION%
  echo   4^) Push origin main --tags
  echo.
  set /p "CONFIRM=Continue? [Y/N]: "
  if /I not "!CONFIRM!"=="Y" (
    echo Cancelled.
    exit /b 0
  )
)

echo.
%PY% scripts\bump_revision.py %VERSION% --notes "%NOTES%" --tag --push %ALLTRACKED% %DRY%
set "RC=%ERRORLEVEL%"
echo.
if not "%RC%"=="0" (
  echo [FAILED] exit code %RC%
  exit /b %RC%
)

if defined DRY (
  echo [OK] Dry-run finished — nothing was pushed.
) else (
  echo [OK] GitHub updated with version %VERSION%
  echo      https://github.com/drpasidth/biz-flow.org/releases/tag/%VERSION%
  echo.
  echo [Cloud] Deploy VERSION/CHANGELOG + sync App Version DB ...
  %PY% scripts\deploy_app_version_changelog.py
  if errorlevel 1 (
    echo [WARN] Cloud file deploy failed — App Version on biz-flow.org may be stale.
  ) else (
    %PY% scripts\_sync_app_version_cloud.py
    if errorlevel 1 (
      echo [WARN] Cloud DB sync failed — open App Version and add %VERSION% manually.
    ) else (
      echo [OK] Cloud App Version synced to %VERSION%
    )
  )
)
echo.
exit /b 0

:usage
echo.
echo Usage:
echo   update-github.bat x.y.z
echo   update-github.bat x.y.z "release notes"
echo   update-github.bat x.y.z "release notes" /DRY
echo   update-github.bat x.y.z "release notes" /NOALL
echo.
echo Examples:
echo   update-github.bat 1.5.1 "Fix WHT export"
echo   update-github.bat 1.6.0 "Tenant backup improvements"
echo   update-github.bat 2.0.0 "Breaking API change"
echo.
echo Rules ^(ISO 29110^):
echo   x = MAJOR  breaking / new baseline
echo   y = MINOR  new backward-compatible features
echo   z = PATCH  bug fixes
echo.
echo Flags:
echo   /DRY    preview only ^(no write/commit/tag/push^)
echo   /NOALL  commit only VERSION+CHANGELOG ^(not other tracked edits^)
echo.
exit /b 1
