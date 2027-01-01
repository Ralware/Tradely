@echo off
setlocal EnableExtensions
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
    if not errorlevel 1 goto :pylauncher
)
python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
    echo [Tradely] No supported Python interpreter was found. Install Python 3.12 or a supported alternative.
    exit /b 1
)
python "%~dp0scripts\start_tradely.py" %*
exit /b %errorlevel%

:pylauncher
py -3 "%~dp0scripts\start_tradely.py" %*
exit /b %errorlevel%
