@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Keep the project independent of other Python installations on this PC.
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYGAME_HIDE_SUPPORT_PROMPT=1"
set "interpreter="
set "fallback="
if defined ODOR_PYTHON goto override

for %%P in (
  "%ProgramFiles%\PsychoPy\python.exe"
  "%ProgramFiles%\PsychoPy3\python.exe"
  "%ProgramFiles(x86)%\PsychoPy\python.exe"
  "%LocalAppData%\Programs\PsychoPy\python.exe"
  "%LocalAppData%\PsychoPy\python.exe"
  "%~d0\Program Files\PsychoPy\python.exe"
  "%~dp0..\.venv\Scripts\python.exe"
) do (
  set "candidate=%%~fP"
  call :probe
  if defined interpreter goto run
)
rem Ignore Microsoft Store aliases, which may open a download prompt.
for /f "delims=" %%P in ('where.exe $PATH:python.exe 2^>nul ^| findstr.exe /i /v /l WindowsApps') do (
  set "candidate=%%P"
  call :probe
  if defined interpreter goto run
)
if not defined fallback goto missing
set "interpreter=%fallback%"
goto run

:probe
if not exist "%candidate%" exit /b
"%candidate%" -I -B -c "import importlib.util as u,sys;sys.exit(2 if sys.version_info < (3,8) else 0 if all(u.find_spec(p) for p in ('psychopy','PyQt5')) else 3)" >nul 2>&1
if "%errorlevel%"=="0" set "interpreter=%candidate%"
if "%errorlevel%"=="3" if not defined fallback set "fallback=%candidate%"
exit /b

:override
set "interpreter=%ODOR_PYTHON:"=%"
if not exist "%interpreter%" goto missing
goto run

:missing
echo [ERROR] No usable Python found. Install PsychoPy Standalone for Windows.
echo Check ODOR_PYTHON or specify the full path to its python.exe, e.g. in cmd:
echo set "ODOR_PYTHON=C:\Program Files\PsychoPy\python.exe"
echo See README.md for setup instructions.
exit /b 1

:run
if /i "%~1"=="--check" goto check
if /i "%~1"=="--windowed" goto windowed
"%interpreter%" -B "%~dp0..\run.py" %*
set "status=%errorlevel%"
if not "%status%"=="0" if "%~1"=="" echo Check the Python environment with 02_*.cmd or windows\launch.cmd --check.
exit /b %status%

:windowed
rem One-time bootstrap when the native shortcut has not yet been created.
for %%P in ("%interpreter%") do set "windowless=%%~dpPpythonw.exe"
if not exist "%windowless%" goto fallbackConsole
start "" "%windowless%" -B "%~dp0..\run.py" console
exit /b %errorlevel%

:fallbackConsole
"%interpreter%" -B "%~dp0..\run.py" console
exit /b %errorlevel%

:check
"%interpreter%" -B "%~dp0check.py"
exit /b %errorlevel%
