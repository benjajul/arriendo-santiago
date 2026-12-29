@echo off
REM Crea (o rehace) la tarea de Windows "Arriendo Santiago": todos los lunes a las 09:00
REM corre actualizar_datos.bat y deja el registro en ultima_actualizacion.log.
REM Si a esa hora el computador estaba apagado, dormido o sin tu sesion iniciada,
REM la tarea corre apenas vuelvas a entrar (antes se perdia ese lunes).
REM Tambien despierta al computador si esta en suspension y no se corta si pasas a bateria.
REM Para quitarla:  schtasks /Delete /TN "Arriendo Santiago" /F
cd /d "%~dp0"

echo Revisando como estaba la tarea antes del cambio...
> tarea_diagnostico.txt echo === Antes del cambio (%date% %time%) ===
schtasks /Query /TN "Arriendo Santiago" /V /FO LIST >> tarea_diagnostico.txt 2>&1

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0programar_semanal.ps1" >> tarea_diagnostico.txt 2>&1
set ERR=%errorlevel%

>> tarea_diagnostico.txt echo.
>> tarea_diagnostico.txt echo === Despues del cambio ===
schtasks /Query /TN "Arriendo Santiago" /V /FO LIST >> tarea_diagnostico.txt 2>&1
>> tarea_diagnostico.txt echo.
>> tarea_diagnostico.txt echo === Ultimas ejecuciones registradas ===
powershell -NoProfile -Command "Get-ScheduledTaskInfo -TaskName 'Arriendo Santiago' | Format-List LastRunTime,LastTaskResult,NextRunTime,NumberOfMissedRuns" >> tarea_diagnostico.txt 2>&1
powershell -NoProfile -Command "Get-CimInstance Win32_PowerPlan -Namespace root\cimv2\power -Filter 'IsActive=True' | Select-Object -ExpandProperty ElementName" >> tarea_diagnostico.txt 2>&1
powercfg /waketimers >> tarea_diagnostico.txt 2>&1

if not "%ERR%"=="0" (
  echo No se pudo crear la tarea. El detalle quedo en tarea_diagnostico.txt
) else (
  echo Tarea lista: todos los lunes a las 09:00, o apenas entres si ese momento se paso.
  echo El registro de cada corrida queda en ultima_actualizacion.log
)
if /i not "%~1"=="auto" pause
