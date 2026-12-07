@echo off
REM Primera publicacion: ubica los workflows y sube todo a GitHub.
cd /d "%~dp0"
if exist "_mover_a_.github_workflows" (
  if not exist ".github\workflows" mkdir ".github\workflows"
  move /Y "_mover_a_.github_workflows\*.yml" ".github\workflows\" >nul
  rmdir "_mover_a_.github_workflows"
)
if not exist ".git" git init -b main
git add .
git commit -m "Primera version: buscador de arriendos"
git remote get-url origin >nul 2>&1 || git remote add origin https://github.com/benjajul/arriendo-santiago.git
git push -u origin main
echo.
echo Listo. Ahora activa GitHub Pages: Settings ^> Pages ^> Source: GitHub Actions
pause
