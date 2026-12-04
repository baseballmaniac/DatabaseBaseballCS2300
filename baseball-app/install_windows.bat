@echo off
rem Installs what the baseball database project needs on Windows: Python, SQLite and Git.
rem
rem Usage:  double-click this file, or type  baseball-app\install_windows.bat
rem
rem Uses winget, which comes with Windows 10 and 11. Only what is missing is installed.
setlocal
set "FAILED="

where winget >nul 2>&1
if errorlevel 1 goto no_winget

rem "python" can be a Microsoft Store placeholder, so ask it to actually run something.
python -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1
if not errorlevel 1 goto have_python
py -3 -c "import sys; sys.exit(sys.version_info < (3, 8))" >nul 2>&1
if not errorlevel 1 goto have_python
echo Installing Python...
winget install --id Python.Python.3.12 --exact
if errorlevel 1 set "FAILED=1"
goto check_sqlite
:have_python
echo Python is already installed.

:check_sqlite
where sqlite3 >nul 2>&1
if not errorlevel 1 goto have_sqlite
echo Installing SQLite...
winget install --id SQLite.SQLite --exact
if errorlevel 1 set "FAILED=1"
goto check_git
:have_sqlite
echo SQLite is already installed.

:check_git
where git >nul 2>&1
if not errorlevel 1 goto have_git
echo Installing Git, which includes Git Bash...
winget install --id Git.Git --exact
if errorlevel 1 set "FAILED=1"
goto summary
:have_git
echo Git is already installed.

:summary
echo.
if defined FAILED goto failed
echo Done. If anything was just installed, close this window and open a new one.
echo Then, from the project folder in Git Bash:  bash baseball-app/import_excel.sh excel.db
pause
exit /b 0

:no_winget
echo winget was not found. Install "App Installer" from the Microsoft Store, then run this again.
pause
exit /b 1

:failed
echo Something did not install. See the messages above.
pause
exit /b 1
