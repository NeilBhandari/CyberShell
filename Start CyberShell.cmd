@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>&1
if errorlevel 1 (
    python start.py --open %*
) else (
    py -3 start.py --open %*
)
set "result=%errorlevel%"
popd
if not "%result%"=="0" if not "%result%"=="130" pause
exit /b %result%
