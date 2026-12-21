@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
call windows\launch.cmd publish %*
set "result=%errorlevel%"
popd
pause
exit /b %result%
