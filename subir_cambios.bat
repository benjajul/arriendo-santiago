@echo off
REM Sube los cambios a GitHub (y ubica los workflows nuevos si los hay).
cd /d "%~dp0"
if exist "_nuevo_workflow" (
  if not exist ".github\workflows" mkdir ".github\workflows"
  move /Y "_nuevo_workflow\*.yml" ".github\workflows\" >nul
  rmdir "_nuevo_workflow"
)
git add -A
git commit -m "Scrapers reales: Portal Inmobiliario, Yapo y Chilepropiedades"
git pull --rebase --autostash
git push
echo.
echo Listo. Ahora corre en GitHub: Actions ^> Scraping semanal de arriendos ^> Run workflow
pause
