@echo off
REM Crea una tarea de Windows que corre actualizar_datos.bat todos los lunes a las 09:00.
REM El computador debe estar encendido y con tu sesion iniciada a esa hora.
REM (La ruta de la carpeta no debe tener espacios.)
REM Para quitarla:  schtasks /Delete /TN "Arriendo Santiago" /F
cd /d "%~dp0"
schtasks /Create /F /SC WEEKLY /D MON /ST 09:00 /TN "Arriendo Santiago" /TR "cmd /c %~dp0actualizar_datos.bat auto > %~dp0ultima_actualizacion.log 2>&1"
if errorlevel 1 (
  echo No se pudo crear la tarea.
) else (
  echo Tarea creada: todos los lunes a las 09:00. El registro queda en ultima_actualizacion.log
)
pause
