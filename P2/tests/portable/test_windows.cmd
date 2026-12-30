@echo off
setlocal EnableExtensions DisableDelayedExpansion
if /i not "%OS%"=="Windows_NT" goto :usage
if "%~2"=="" goto :usage
if not "%~3"=="" goto :usage
if exist "%~f1" (
  echo Output directory already exists. Choose a new path. 1>&2
  exit /b 2
)
for %%F in (result.json sources.json vector.log) do if not exist "%~f2\%%F" (
  echo Missing %%F. Extract the matching Linux reference.zip before running. 1>&2
  exit /b 2
)
if /i not "%VSCMD_ARG_TGT_ARCH%"=="x64" goto :tools
for %%T in (cmake.exe ctest.exe cl.exe nmake.exe dumpbin.exe rc.exe mt.exe) do (
  where.exe %%T >nul 2>&1 || goto :tools
)
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "VSLANG=1033"
where.exe py.exe >nul 2>&1
if errorlevel 1 goto :python
py.exe -3 -B "%~dp0test_portable.py" --output "%~f1" --reference "%~f2"
exit /b %ERRORLEVEL%

:python
where.exe python.exe >nul 2>&1 || goto :tools
python.exe -B "%~dp0test_portable.py" --output "%~f1" --reference "%~f2"
exit /b %ERRORLEVEL%

:tools
echo Use an x64 Native Tools Command Prompt for Visual Studio, CMake 3.22+ and Python 3.10+. 1>&2
exit /b 2

:usage
echo Usage: test_windows.cmd NEW_OUTPUT_DIR EXTRACTED_LINUX_REFERENCE_DIR 1>&2
exit /b 2
