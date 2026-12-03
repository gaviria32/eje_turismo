@echo off
REM Arranca todo Eje Turismo (base de datos, migraciones, tunel, app y webhooks).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar.ps1" %*
