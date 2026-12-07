@echo off
REM ============================================================
REM  Actualiza los avisos de Portal Inmobiliario y Yapo desde
REM  este computador y los publica en la pagina.
REM  (Esos portales bloquean a los servidores de GitHub.)
REM
REM  Doble clic para correrlo a mano. La tarea programada lo
REM  llama con el parametro "auto" (sin pausas al final).
REM ============================================================
setlocal
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\arriendo-santiago\venv"
set "VPY=%VENV%\Scripts\python.exe"

if exist "%VPY%" goto :deps

REM --- buscar Python (py, python o Anaconda) ---
set "PY="
py -3 -c "import sys" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys" >nul 2>&1 && set "PY=python"
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY goto :nopython

echo Preparando Python (solo la primera vez)...
%PY% -m venv "%VENV%"
if errorlevel 1 goto :nopython

:deps
"%VPY%" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :fail

echo.
echo Bajando la ultima version de GitHub...
git pull --rebase --autostash
if errorlevel 1 goto :fail

echo.
echo Leyendo Portal Inmobiliario y Yapo. Tarda entre 1 y 3 horas: deja el computador encendido.
"%VPY%" -m scraper.run --sources portalinmobiliario yapo
if errorlevel 1 goto :fail

git add docs/data
git diff --cached --quiet
if not errorlevel 1 (
  echo Sin cambios en los avisos.
  goto :end
)
git commit -q -m "datos: actualizacion desde el computador"
git pull --rebase --autostash
git push
if errorlevel 1 goto :fail
echo.
echo Listo. La pagina se actualiza en un par de minutos.
goto :end

:nopython
echo.
echo No encontre Python. Instalalo desde https://www.python.org/downloads/
echo marcando "Add python.exe to PATH", y vuelve a correr este archivo.
goto :end

:fail
echo.
echo Algo fallo. Revisa los mensajes de arriba.

:end
if /i not "%~1"=="auto" pause
endlocal
