@echo off
REM ============================================================
REM  Actualiza desde este computador los avisos que GitHub no
REM  puede leer (esos portales bloquean a sus servidores):
REM   - arriendos: Portal Inmobiliario y Yapo
REM   - autos: Yapo, Mercado Libre, Chileautos y automotoras
REM   - venta de viviendas: Portal Inmobiliario y Yapo
REM   - arriendos V Region: Portal Inmobiliario y Yapo
REM   - terrenos: Yapo (Chilepropiedades lo lee GitHub)
REM   - vacaciones: Yapo (Chilepropiedades lo lee GitHub)
REM   - bicicletas: Yapo
REM   Portal Inmobiliario se turna: semanas impares venta, semanas pares arriendos V Region.
REM  y los publica en la pagina.
REM
REM  Doble clic para correrlo a mano. La tarea programada lo
REM  llama con el parametro "auto" (sin pausas al final).
REM ============================================================
setlocal
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\arriendo-santiago\venv"
set "VPY=%VENV%\Scripts\python.exe"
set "TMPD=%TEMP%\arriendo-santiago"
if not exist "%TMPD%" mkdir "%TMPD%"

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
REM Deja la carpeta igual a GitHub (descarta datos a medio subir de una corrida anterior).
REM Si cambiaste codigo a mano, subelo antes con subir_cambios.bat.
if exist ".git\rebase-merge" git rebase --abort
if exist ".git\rebase-apply" git rebase --abort
git fetch -q origin main
if errorlevel 1 goto :fail
git reset -q --hard origin/main
if errorlevel 1 goto :fail

echo.
echo Leyendo arriendos de Portal Inmobiliario y Yapo. Tarda entre 3 y 6 horas: deja el computador encendido.
REM En el computador no hay limite de 6 horas: se leen mas fichas (gastos comunes, mapa, equipamiento).
"%VPY%" -m scraper.run --sources portalinmobiliario yapo --detail-minutes 150
if errorlevel 1 goto :fail

echo.
echo Leyendo autos (Yapo, Mercado Libre, Chileautos y automotoras). Tarda entre 3 y 5 horas.
REM Si falla un portal de autos, igual se publican los arriendos.
"%VPY%" -m scraper.autos.run --detail-minutes 40
if errorlevel 1 echo Aviso: hubo un problema con los autos; se publican los arriendos igual.

echo.
echo Leyendo venta de casas y departamentos (Portal Inmobiliario y Yapo). Tarda unas 3 horas.
REM Son mas de 70.000 avisos: cada semana se lee una parte, empezando por una busqueda distinta.
"%VPY%" -m scraper.run --seccion venta --sources portalinmobiliario yapo --listing-minutes 75 --detail-minutes 20
if errorlevel 1 echo Aviso: hubo un problema con la venta de viviendas; se publica lo demas igual.

echo.
echo Leyendo arriendos de la V Region (Portal Inmobiliario y Yapo). Tarda entre 1 y 2 horas.
"%VPY%" -m scraper.run --seccion arriendos_v --sources portalinmobiliario yapo --detail-minutes 15
if errorlevel 1 echo Aviso: hubo un problema con los arriendos de la V Region; se publica lo demas igual.

echo.
echo Leyendo terrenos y parcelas (Yapo). Tarda alrededor de 1 hora.
"%VPY%" -m scraper.run --seccion terrenos --sources yapo --listing-minutes 60 --detail-minutes 10
if errorlevel 1 echo Aviso: hubo un problema con los terrenos; se publica lo demas igual.

echo.
echo Leyendo arriendos de vacaciones del litoral central (Yapo). Tarda unos 20 minutos.
"%VPY%" -m scraper.run --seccion vacaciones --sources yapo --detail-minutes 15
if errorlevel 1 echo Aviso: hubo un problema con vacaciones; se publica lo demas igual.

echo.
echo Leyendo bicicletas (Yapo). Tarda alrededor de 1 hora.
"%VPY%" -m scraper.bicicletas.run --listing-minutes 70
if errorlevel 1 echo Aviso: hubo un problema con las bicicletas; se publica lo demas igual.

echo.
echo Juntando con los datos que ya estan en GitHub...
set /a INTENTO=0
:subir
set /a INTENTO+=1
git fetch -q origin main
REM El historico se junta sobre la version de GitHub (no se pierde lo que registro GitHub esta semana)
git checkout origin/main -- historico 2>nul
git show origin/main:data/estado.json > "%TMPD%\remoto_estado.json" 2>nul
if errorlevel 1 git show origin/main:docs/data/listings.json > "%TMPD%\remoto_estado.json"
git show origin/main:docs/data/meta.json > "%TMPD%\remoto_meta.json"
"%VPY%" -m scraper.combine "%TMPD%\remoto_estado.json" "%TMPD%\remoto_meta.json"
if errorlevel 1 goto :fail
echo []> "%TMPD%\autos_estado.json"
echo {}> "%TMPD%\autos_meta.json"
git show origin/main:data/autos_estado.json > "%TMPD%\autos_estado.json" 2>nul
git show origin/main:docs/autos/data/meta.json > "%TMPD%\autos_meta.json" 2>nul
if exist "data\autos_ultima_corrida.json" "%VPY%" -m scraper.autos.run combine "%TMPD%\autos_estado.json" "%TMPD%\autos_meta.json"
echo []> "%TMPD%\venta_estado.json"
echo {}> "%TMPD%\venta_meta.json"
git show origin/main:data/venta_estado.json > "%TMPD%\venta_estado.json" 2>nul
git show origin/main:docs/venta/data/meta.json > "%TMPD%\venta_meta.json" 2>nul
if exist "data\venta_ultima_corrida.json" "%VPY%" -m scraper.combine "%TMPD%\venta_estado.json" "%TMPD%\venta_meta.json" --seccion venta
echo []> "%TMPD%\av_estado.json"
echo {}> "%TMPD%\av_meta.json"
git show origin/main:data/arriendos_v_estado.json > "%TMPD%\av_estado.json" 2>nul
git show origin/main:docs/arriendos-v/data/meta.json > "%TMPD%\av_meta.json" 2>nul
if exist "data\arriendos_v_ultima_corrida.json" "%VPY%" -m scraper.combine "%TMPD%\av_estado.json" "%TMPD%\av_meta.json" --seccion arriendos_v
echo []> "%TMPD%\te_estado.json"
echo {}> "%TMPD%\te_meta.json"
git show origin/main:data/terrenos_estado.json > "%TMPD%\te_estado.json" 2>nul
git show origin/main:docs/terrenos/data/meta.json > "%TMPD%\te_meta.json" 2>nul
if exist "data\terrenos_ultima_corrida.json" "%VPY%" -m scraper.combine "%TMPD%\te_estado.json" "%TMPD%\te_meta.json" --seccion terrenos
echo []> "%TMPD%\va_estado.json"
echo {}> "%TMPD%\va_meta.json"
git show origin/main:data/vacaciones_estado.json > "%TMPD%\va_estado.json" 2>nul
git show origin/main:docs/vacaciones/data/meta.json > "%TMPD%\va_meta.json" 2>nul
if exist "data\vacaciones_ultima_corrida.json" "%VPY%" -m scraper.combine "%TMPD%\va_estado.json" "%TMPD%\va_meta.json" --seccion vacaciones
echo []> "%TMPD%\bi_estado.json"
echo {}> "%TMPD%\bi_meta.json"
git show origin/main:data/bicicletas_estado.json > "%TMPD%\bi_estado.json" 2>nul
git show origin/main:docs/bicicletas/data/meta.json > "%TMPD%\bi_meta.json" 2>nul
if exist "data\bicicletas_ultima_corrida.json" "%VPY%" -m scraper.bicicletas.run combine "%TMPD%\bi_estado.json" "%TMPD%\bi_meta.json"
git reset -q origin/main
git add docs/data docs/autos/data docs/venta/data docs/arriendos-v/data docs/terrenos/data docs/vacaciones/data docs/bicicletas/data data historico
git diff --cached --quiet
if not errorlevel 1 (
  echo Sin cambios en los avisos.
  goto :end
)
git commit -q -m "datos: actualizacion desde el computador"
git push -q origin HEAD:main
if not errorlevel 1 goto :ok
if %INTENTO% lss 3 (
  echo GitHub recibio otros datos recien; vuelvo a juntar...
  timeout /t 10 /nobreak >nul
  goto :subir
)
goto :fail

:ok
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
