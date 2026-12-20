@echo off
setlocal
pushd "%~dp0.." || exit /b 1
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" %*
) else if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" %*
) else if defined VIRTUAL_ENV (
  python %*
) else (
  py -3.12 -V >nul 2>nul
  if not errorlevel 1 (
    py -3.12 %*
  ) else (
    python %*
  )
)
set "result=%errorlevel%"
if not "%result%"=="0" echo Please check Python 3.12 and the instructions in README.md.
popd
exit /b %result%
