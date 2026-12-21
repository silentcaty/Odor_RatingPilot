@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
call windows\launch.cmd
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
