@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul

REM ============================================================
REM  Biz-Flow — check version on GitHub (tags + VERSION file)
REM  Usage (PowerShell):
REM    .\check-github-version.bat
REM    .\check-github-version.bat /BROWSER
REM ============================================================

cd /d "%~dp0"
if errorlevel 1 (
  echo [ERROR] Cannot cd to script directory.
  exit /b 1
)

if /I "%~1"=="/?" goto :usage
if /I "%~1"=="-h" goto :usage
if /I "%~1"=="--help" goto :usage

set "OPENBROWSER="
if /I "%~1"=="/BROWSER" set "OPENBROWSER=1"
if /I "%~1"=="/WEB" set "OPENBROWSER=1"

where git >nul 2>&1
if errorlevel 1 (
  echo [ERROR] git not found in PATH.
  exit /b 1
)

set "REPO_WEB=https://github.com/drpasidth/biz-flow.org"
set "TAGS_WEB=%REPO_WEB%/tags"
set "VERSION_WEB=%REPO_WEB%/blob/main/VERSION"
set "CHANGELOG_WEB=%REPO_WEB%/blob/main/CHANGELOG.md"

echo.
echo ========================================
echo  Biz-Flow version check
echo  Repo : %CD%
echo ========================================
echo.

echo [1] Local VERSION file
set "LOCAL_VER="
if exist "VERSION" (
  set /p LOCAL_VER=<VERSION
  echo     VERSION = !LOCAL_VER!
) else (
  echo     ^(missing VERSION file^)
)
echo.

echo [2] Fetch tags from origin ...
git fetch origin --tags --quiet
if errorlevel 1 (
  echo     [WARN] git fetch failed — showing local cache only
) else (
  echo     OK
)
echo.

echo [3] Tags ^(x.y.z preferred, then others^)
set "LATEST="
set "LATEST_OTHER="
set "COUNT=0"
REM Prefer ISO 29110 x.y.z tags (1.5.0, 2.0.0) over legacy date tags (v2026.10.16)
for /f "delims=" %%T in ('git tag -l "[0-9]*.[0-9]*.[0-9]*" --sort=-v:refname 2^>nul') do (
  set /a COUNT+=1
  if not defined LATEST set "LATEST=%%T"
  if !COUNT! LEQ 10 echo     %%T
)
for /f "delims=" %%T in ('git tag -l "v*" --sort=-v:refname 2^>nul') do (
  set /a COUNT+=1
  if not defined LATEST_OTHER set "LATEST_OTHER=%%T"
  echo     %%T  ^(legacy^)
)
if "!COUNT!"=="0" echo     ^(no tags found^)
if not defined LATEST if defined LATEST_OTHER set "LATEST=!LATEST_OTHER!"
echo.

echo [4] Remote tag refs on origin
git ls-remote --tags --refs origin
echo.

echo [5] Current HEAD
for /f "delims=" %%B in ('git rev-parse --abbrev-ref HEAD 2^>nul') do set "BRANCH=%%B"
for /f "delims=" %%H in ('git rev-parse --short HEAD 2^>nul') do set "HEADSHORT=%%H"
echo     Branch = !BRANCH!
echo     HEAD   = !HEADSHORT!
for /f "delims=" %%D in ('git describe --tags --abbrev=0 2^>nul') do set "DESC=%%D"
if defined DESC echo     Nearest tag = !DESC!
if defined LATEST (
  for /f "delims=" %%S in ('git rev-parse --short "!LATEST!"^{} 2^>nul') do echo     Tag !LATEST! commit = %%S
)
echo.

echo [6] Summary
echo     Local VERSION file : !LOCAL_VER!
echo     Latest tag         : !LATEST!
echo.
echo     GitHub Tags        : %TAGS_WEB%
if defined LATEST echo     Latest tag URL     : %REPO_WEB%/releases/tag/!LATEST!
echo     VERSION on main    : %VERSION_WEB%
echo     CHANGELOG on main  : %CHANGELOG_WEB%
echo.

if defined OPENBROWSER (
  echo Opening GitHub in browser ...
  start "" "%TAGS_WEB%"
  if defined LATEST start "" "%REPO_WEB%/releases/tag/!LATEST!"
)

echo [OK] Done.
echo.
exit /b 0

:usage
echo.
echo Usage:
echo   check-github-version.bat
echo   check-github-version.bat /BROWSER
echo.
echo In PowerShell always use:
echo   .\check-github-version.bat
echo.
exit /b 1
