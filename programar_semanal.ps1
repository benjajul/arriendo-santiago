# Crea (o rehace) la tarea "Arriendo Santiago". La llama programar_semanal.bat.
$ErrorActionPreference = 'Stop'
$c = Split-Path -Parent $MyInvocation.MyCommand.Path
$bat = Join-Path $c 'actualizar_datos.bat'
$log = Join-Path $c 'ultima_actualizacion.log'
$arg = '/c ""{0}" auto > "{1}" 2>&1"' -f $bat, $log
$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $arg -WorkingDirectory $c
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At '09:00'
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
       -ExecutionTimeLimit (New-TimeSpan -Hours 14) -MultipleInstances IgnoreNew
$p = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Arriendo Santiago' -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null
