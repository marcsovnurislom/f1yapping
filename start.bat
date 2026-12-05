@echo off
rem F(1Y)apping: one double-click from a fresh clone to a running site.
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto :nopython
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" 2>nul || goto :nopython

if not exist ".venv\Scripts\python.exe" (
  echo Creating .venv ...
  %PY% -m venv .venv || goto :fail
)
echo Installing packages (first run only takes a minute) ...
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt || goto :fail
.venv\Scripts\python manage.py quickstart --serve %* || goto :fail
goto :eof

:nopython
echo Python 3.12 or newer is needed: https://www.python.org/downloads/
echo While installing, tick "Add python.exe to PATH". Then run start.bat again.
pause
exit /b 1

:fail
echo Something went wrong, see the messages above.
pause
exit /b 1
