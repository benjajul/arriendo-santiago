@echo off
REM Abre la pagina localmente en http://localhost:8000
cd /d "%~dp0docs"
start "" http://localhost:8000
python -m http.server 8000
